#!/usr/bin/env python3
"""Build Wave 2B Minish Cap 4-tile wall kits and un-clipped DFR1 door frames:
  - D3 Kalyxo Castle (Main $92, Castle/HC $93, Royal Throne $8A, Prison $94/$91,
    Sewer $95/$96) in Bank $71 slice 0 ($719800..$71B5FF) + DFR1 ($71B600..$71BFFF)
  - S1 Shrine of Wisdom ($9A) in Bank $72 ($72C000..$72E5FF) + DFR1 ($72E600..$72EFFF)
  - S2 Shrine of Power ($8B) in Bank $72 ($72C000..$72E5FF) + DFR1 ($72E600..$72EFFF)

Reuses Wave 1 / D6 builders cleanly without duplicating corner/masking logic.
Rules R1-R6:
  - Full 4-tile (32px) MC straight walls, mitered 100..10F corners, 009..014 diags,
    walkable inner lips ($00), jumpable lower ledges ($28/$2A).
  - Un-clipped 6x4 / 4x6 DFR1 doors ($FFFF outer coping corners + 1px dark rim),
    upright South locks/shutters, 10x6 Grandexit_S, 6x4 StairUp/Down.
  - Monotonic luminance ramps (Pal 2 LO == Pal 2 HI), zero private_row, zero $DF-$FE
    OOSG consumption, and 1:1 profile <-> sync_style.
  - Preserves 059 Royal Throne Slot 3/5/6 crest/arches at $64A000..$64ACC4 and S2
    Shrine of Power $5D animated Capcom lava stream.

Usage:
  python3 Scripts/Generate/build_wave2b_dungeon_kits.py --preview /tmp/wave2b_preview.png
  python3 Scripts/Generate/build_wave2b_dungeon_kits.py --build --rom /path/to/base.sfc
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_d6_goron_kits as d6b  # noqa: E402
import build_wave1_dungeon_kits as w1  # noqa: E402
import gen_wall_profiles as gwp  # noqa: E402
import interiors_mc_common as imc  # noqa: E402
import lz2  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import sheet_codec  # noqa: E402
import stage_wall_kit as swk  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402

WALL_PROFILES_JSON = REPO / "Dungeons/Data/wall_profiles/wall_profiles.json"
WALL_PROFILES_DIR = REPO / "Dungeons/Data/wall_profiles"
KITS_DIR = REPO / "Dungeons/Data/kits"
MC_KITS_DIR = REPO / "Dungeons/Data/mc_kits"
MANIFEST_PATH = REPO / "Data/graphics/yaze_editable_manifest.json"
DEFAULT_BASE_ROM = Path("/tmp/oos-mc4t-wave2b/base_168_f18b.sfc")

Tile8 = w1.Tile8
TileGrid = w1.TileGrid

# Verified RGB -> 1..7 quantization map for _MC Style/minish_castle_01.png walls/doors.
MC01_WALL_RGB: dict[tuple[int, int, int], int] = {
    (0, 0, 0): 1,
    (40, 40, 48): 1,
    (56, 48, 64): 2,
    (88, 48, 56): 2,
    (80, 64, 80): 3,
    (136, 80, 88): 3,
    (104, 104, 128): 4,
    (152, 112, 128): 4,
    (144, 136, 168): 5,
    (192, 152, 144): 5,
    (184, 168, 200): 6,
    (232, 208, 240): 7,
    (232, 216, 208): 7,
    (240, 232, 248): 7,
}

MC01_DOOR_RGB: dict[tuple[int, int, int], int] = {
    **MC01_WALL_RGB,
    (48, 0, 24): 1,
    (72, 0, 40): 2,
    (104, 0, 56): 3,
    (152, 0, 80): 4,
    (192, 8, 88): 5,
    (104, 88, 128): 4,
    (80, 96, 104): 3,
    (112, 136, 144): 4,
    (96, 112, 152): 4,
    (160, 176, 192): 5,
    (168, 144, 136): 5,
    (192, 168, 168): 5,
    (216, 184, 192): 6,
    (216, 192, 192): 6,
    (208, 216, 232): 6,
    (248, 248, 248): 7,
    (255, 0, 255): 1,  # outer door shoulder key -> crisp dark 1px border
}

# Exact room sets (44 Wave 2B rooms total)
D3_MAIN_ROOMS = (
    0x029, 0x030, 0x039, 0x047, 0x048, 0x049, 0x051,
    0x056, 0x057, 0x058, 0x066, 0x067, 0x068,
)
D3_HC_ROOMS = (0x001, 0x050, 0x052, 0x060, 0x061, 0x062)
D3_THRONE_ROOMS = (0x059,)
D3_PRISON_01_ROOMS = (0x054, 0x055, 0x070, 0x080)
D3_PRISON_4F_ROOMS = (0x064, 0x065)
D3_SEWER_12_ROOMS = (0x071, 0x081, 0x082)
D3_SEWER_04_ROOMS = (0x072,)
S1_ROOMS = (0x07A, 0x08A, 0x09A, 0x0AA, 0x0BA, 0x0CA)
S2_ROOMS = (0x073, 0x074, 0x075, 0x076, 0x083, 0x084, 0x085, 0x086)

# D3 Castle unhooked doors/curtain (0x32 078A, 0x40/0x46 $01AD41) + $173 runner trim
D3_CASTLE_PROTECTED = {
    0: frozenset({
        0x000, 0x007, 0x008, 0x009, 0x00D, 0x013, 0x014, 0x015, 0x016,
        0x017, 0x018, 0x019, 0x01A, 0x01D, 0x02C, 0x02D, 0x02E, 0x02F,
        0x03C, 0x03D, 0x03E, 0x03F,
    }),
    1: frozenset({
        0x040, 0x041, 0x042, 0x043, 0x044, 0x046, 0x047, 0x048, 0x049,
        0x04A, 0x04B, 0x04D, 0x04E, 0x050, 0x051, 0x053, 0x054, 0x057,
        0x058, 0x05D, 0x05E, 0x060, 0x061, 0x068, 0x069, 0x06D, 0x06E,
        0x070, 0x071, 0x078, 0x079, 0x07D, 0x07E,
    }),
    2: frozenset({
        0x088, 0x089, 0x09C, 0x09D, 0x0AB, 0x0AC, 0x0AD, 0x0AE, 0x0AF,
        0x0B5, 0x0B6, 0x0B8, 0x0B9,
    }),
}

# Shared Prison + Sewer free pool intersection so both wings share D3 Dungeon DFR1 indices
PRISON_SEWER_SHARED_SLOT1_DOOR_POOL = [
    0x040, 0x041, 0x042, 0x043, 0x044, 0x046, 0x047, 0x048, 0x049, 0x04A, 0x04B, 0x04C,
    0x04F, 0x050, 0x051, 0x052, 0x053, 0x054, 0x055, 0x056, 0x057, 0x058, 0x05B, 0x05C,
    0x05F, 0x060, 0x061, 0x062, 0x063, 0x064, 0x066, 0x068, 0x069, 0x06F, 0x070, 0x071, 0x07F,
]
PRISON_SEWER_SHARED_SLOT3_PASSAGE_POOL = [
    0x0C1, 0x0C7, 0x0C8, 0x0CC, 0x0CD, 0x0CE, 0x0CF, 0x0D0, 0x0D2, 0x0D3, 0x0D4, 0x0D5,
    0x0D6, 0x0D7, 0x0DC, 0x0DD, 0x0DE, 0x0DF, 0x0E6, 0x0E7, 0x0F4, 0x0F5, 0x0F6, 0x0F7,
    0x0F9, 0x0FA,
]

# Nonwall protected chars (from full z3ed all-states traces)
D3_PRISON_NONWALL = {
    0: frozenset({0x008, 0x015, 0x018, 0x019, 0x01A}),
    1: frozenset({0x04D, 0x04E, 0x05D, 0x05E, 0x06D, 0x06E, 0x07D, 0x07E}),
    2: frozenset({0x0B8, 0x0B9}),
    3: frozenset({
        0x0C6, 0x0C8, 0x0C9, 0x0CC, 0x0CD, 0x0D2, 0x0D3, 0x0D8, 0x0D9, 0x0DC, 0x0DD,
        0x0E0, 0x0E1, 0x0E2, 0x0E3, 0x0E4, 0x0EB, 0x0EE, 0x0EF, 0x0F0, 0x0F1, 0x0F3,
        0x0FB, 0x0FE, 0x0FF,
    }),
}

D3_SEWER_NONWALL = {
    0: frozenset({0x007, 0x008, 0x00D, 0x015, 0x016, 0x017, 0x018, 0x019, 0x01A, 0x02E, 0x02F, 0x03E, 0x03F}),
    1: frozenset({0x045, 0x06A, 0x06B, 0x06C, 0x07A, 0x07B}),
    2: frozenset({
        0x08C, 0x08D, 0x08E, 0x08F, 0x090, 0x091, 0x092, 0x093, 0x096, 0x097, 0x098, 0x099,
        0x09D, 0x0A2, 0x0A3, 0x0A4, 0x0A5, 0x0AC, 0x0B8, 0x0B9, 0x0BC, 0x0BD, 0x0BE, 0x0BF,
    }),
    3: frozenset({0x0C6, 0x0CA, 0x0CB, 0x0DA, 0x0DB, 0x0E1, 0x0E2, 0x0E3}),
}

S1_NONWALL = {
    0: frozenset({
        0x000, 0x007, 0x008, 0x013, 0x014, 0x015, 0x016, 0x017, 0x018, 0x019, 0x01A,
        0x02E, 0x02F, 0x03E, 0x03F,
    }),
    1: frozenset({
        0x040, 0x041, 0x042, 0x046, 0x04D, 0x04E, 0x050, 0x051, 0x05D, 0x05E,
        0x062, 0x063, 0x068, 0x06D, 0x06E, 0x07D, 0x07E,
    }),
    2: frozenset({0x090, 0x09D, 0x0AC, 0x0B8, 0x0B9}),
    3: frozenset({
        0x0C6, 0x0CA, 0x0CB, 0x0CC, 0x0CD, 0x0D0, 0x0DA, 0x0DB, 0x0DC, 0x0DD,
        0x0E0, 0x0E1, 0x0E2, 0x0E3, 0x0E4, 0x0E5, 0x0E6, 0x0E7, 0x0E9, 0x0EA, 0x0EC, 0x0ED, 0x0EE, 0x0EF,
        0x0F1, 0x0F2, 0x0F4, 0x0F6, 0x0F7, 0x0F9, 0x0FA, 0x0FC, 0x0FD, 0x0FE, 0x0FF,
    }),
    5: frozenset({
        0x140, 0x141, 0x142, 0x143, 0x144, 0x145, 0x148, 0x149, 0x14A, 0x14B,
        0x150, 0x151, 0x152, 0x153, 0x154, 0x155, 0x156, 0x157, 0x158, 0x159, 0x15A, 0x15B,
        0x160, 0x161, 0x162, 0x163, 0x164, 0x165, 0x166, 0x167, 0x168, 0x169, 0x16A, 0x16B,
        0x170, 0x171, 0x17A, 0x17B,
    }),
    6: frozenset({0x180, 0x181, 0x190, 0x191, 0x1A0, 0x1A1}),
}

# S2 protects CaveExit 0x0E chars (0C8,0C9,0D8,0D9,14E,15E,16E,17E) + vanilla doors
S2_NONWALL = {
    0: frozenset({0x008, 0x015, 0x018, 0x019, 0x01A, 0x02E, 0x02F, 0x03E, 0x03F}),
    1: frozenset({0x045, 0x055, 0x06A, 0x06B, 0x06C, 0x07A, 0x07B, 0x07C}),
    2: frozenset({0x09D, 0x0B8, 0x0B9}),
    3: frozenset({
        0x0C6, 0x0C8, 0x0C9, 0x0CC, 0x0CD, 0x0CE, 0x0CF, 0x0D2, 0x0D3, 0x0D4, 0x0D5,
        0x0D6, 0x0D7, 0x0D8, 0x0D9, 0x0DC, 0x0DD, 0x0DE, 0x0DF, 0x0EB, 0x0EE, 0x0EF,
        0x0FB, 0x0FE, 0x0FF,
    }),
    5: frozenset({0x14E, 0x15E, 0x16E, 0x17E}),
}

# Palettes (strictly monotonic 1..7)
D3_CASTLE_WALLS = ["$1464", "$20C8", "$2D2C", "$3D90", "$4E14", "$5E97", "$6B1B"]
D3_CASTLE_DOORS = ["$0C44", "$1488", "$20EC", "$2D70", "$3A14", "$4697", "$573B"]
D3_CASTLE_LOWER = ["$1064", "$18C7", "$252B", "$318E", "$3DF2", "$4E75", "$5AF8"]
D3_CASTLE_CEIL  = ["$1C85", "$1C85"]

D3_PRISON_WALLS = ["$0C63", "$14A7", "$210A", "$2D6E", "$3DF2", "$4A76", "$5AD9"]
D3_PRISON_DOORS = ["$0842", "$1485", "$20E9", "$2D4D", "$39B1", "$4635", "$56B8"]
D3_PRISON_LOWER = ["$0C63", "$1486", "$1CE9", "$294C", "$35AF", "$4232", "$4EB5"]
D3_PRISON_CEIL  = ["$0C63", "$14A7", "$210A", "$2D6E", "$3DF2", "$1085", "$1085"]

D3_SEWER_WALLS  = ["$0842", "$10A5", "$1908", "$216B", "$2DCE", "$3E52", "$4ED6"]
D3_SEWER_DOORS  = ["$0842", "$1085", "$1CE9", "$294D", "$35D1", "$4255", "$4EF8"]
D3_SEWER_LOWER  = ["$0842", "$1084", "$18C7", "$212A", "$2D8D", "$3610", "$4293"]
D3_SEWER_CEIL   = ["$0842", "$10A5", "$1908", "$216B", "$2DCE", "$0C63", "$0C63"]

D3_SEWER072_WALLS = ["$0C63", "$14A7", "$212C", "$2DB0", "$3633", "$42B6", "$5339"]
D3_SEWER072_DOORS = ["$0843", "$1486", "$20EB", "$2D6F", "$39F3", "$4A77", "$56FA"]

S1_WALLS = ["$0842", "$10C4", "$1948", "$21CC", "$2E50", "$3AD4", "$4757"]
S1_DOORS = ["$0842", "$1085", "$1D09", "$296D", "$35F1", "$4275", "$4EF8"]
S1_LOWER = ["$0842", "$10A4", "$18E7", "$214A", "$29CE", "$3651", "$42D4"]
S1_CEIL  = ["$0842", "$10C4", "$1948", "$21CC", "$2E50", "$0863", "$0863"]

S2_WALLS = ["$0C43", "$0C6A", "$0CB1", "$1118", "$199D", "$263F", "$42FF"]
S2_DOORS = ["$1043", "$1087", "$14EC", "$1D72", "$2617", "$36BC", "$579F"]
S2_LOWER = ["$0C43", "$1065", "$1488", "$18CB", "$210E", "$2952", "$35B6"]
S2_BASALT = ["$0C43", "$1066", "$1489", "$18CC", "$2110", "$2D74", "$3DF8"]
S2_LAVA  = ["$0849", "$086F", "$0CB6", "$0D1C", "$11DF", "$1A9F", "$2B5F"]


def _verify_ramp(name: str, words: list[str]) -> None:
    lumas = []
    for w in words:
        r, g, b = mck.bgr555_to_rgb(int(w.lstrip("$"), 16))
        lumas.append(0.299 * r + 0.587 * g + 0.114 * b)
    for i in range(1, len(lumas)):
        if lumas[i] + 1.0 < lumas[i - 1]:
            raise RuntimeError(f"{name} non-monotonic luma at {i-1}->{i}: {lumas}")


for _rname, _rwords in (
    ("D3_CASTLE_WALLS", D3_CASTLE_WALLS), ("D3_CASTLE_DOORS", D3_CASTLE_DOORS), ("D3_CASTLE_LOWER", D3_CASTLE_LOWER),
    ("D3_PRISON_WALLS", D3_PRISON_WALLS), ("D3_PRISON_DOORS", D3_PRISON_DOORS), ("D3_PRISON_LOWER", D3_PRISON_LOWER),
    ("D3_SEWER_WALLS", D3_SEWER_WALLS), ("D3_SEWER_DOORS", D3_SEWER_DOORS), ("D3_SEWER_LOWER", D3_SEWER_LOWER),
    ("D3_SEWER072_WALLS", D3_SEWER072_WALLS), ("D3_SEWER072_DOORS", D3_SEWER072_DOORS),
    ("S1_WALLS", S1_WALLS), ("S1_DOORS", S1_DOORS), ("S1_LOWER", S1_LOWER),
    ("S2_WALLS", S2_WALLS), ("S2_DOORS", S2_DOORS), ("S2_LOWER", S2_LOWER), ("S2_BASALT", S2_BASALT), ("S2_LAVA", S2_LAVA),
):
    _verify_ramp(_rname, _rwords)


def _load_effective_sheet_3bpp(rom: bytes, sid: int) -> list[Tile8]:
    """Load 64 3bpp Tile8 grids, preferring Asar-compiled bg_sheet_overrides when present."""
    ov = REPO / f"Core/Generated/dungeon_bg_sheets/sheets/bg{sid:02X}.bin"
    if not ov.exists():
        return mck.load_rom_sheet_3bpp(rom, sid)
    raw_3bpp = bytes(lz2.decompress(ov.read_bytes())[0])
    tiles: list[Tile8] = []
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


def _fancy_exit_chars(rom: bytes) -> frozenset[int]:
    """Chars of the native south fancy dungeon exit (obj2656, 10x8, door types $0A/$0C).

    S1/S2 restore master's native fancy exit (no DFR1 Grandexit_S), so their private
    sheets must keep these chars as the base sheet tiles.
    """
    first, count = gwp.FANCY_EXIT_BLOCK
    return frozenset(gwp.rom_word(rom, gwp.snes_pc(first) + 2 * k) & 0x3FF for k in range(count))


class StrictAllocator:
    """Slot-bounded deduplicating Tile8 allocator supporting separate wall/door slot orders
    and optional fixed char pools (used to align D3 Prison/Sewer DFR1 patterns)."""

    def __init__(self, kit_id: str, rom: bytes, slot_sources: dict[int, int], slot_pools: dict[int, list[int]]):
        self.kit_id = kit_id
        self.slot_sources = slot_sources
        loaded = {sl: _load_effective_sheet_3bpp(rom, sid) for sl, sid in slot_sources.items()}
        sid_map = {slot_sources[sl]: loaded[sl] for sl in loaded}
        w1._apply_dungeon_bg_tile_patches(sid_map)
        self.sheets = loaded
        # Replace highest-entropy vanilla tiles first (preserving deterministic shared-pool order)
        def _tile_entropy(t: Tile8) -> float:
            score = 0.0
            for r in range(8):
                for c in range(8):
                    if c > 0 and t[r][c] != t[r][c - 1]:
                        score += 1.0
                    if r > 0 and t[r][c] != t[r - 1][c]:
                        score += 1.0
                    if t[r][c] != 0:
                        score += 0.1
            return score

        self.slot_pools = {
            s: sorted(chars, key=lambda ch: (-_tile_entropy(loaded[s][ch & 0x3F]), ch))
            for s, chars in slot_pools.items()
        }
        self.allocated_chars: set[int] = set()
        self.tile_types: dict[int, int] = {}
        self._dedup: dict[str, list[tuple[int, Tile8]]] = {"wall": [], "door": [], "passage": []}

    def _pop_from(self, slot_order: tuple[int, ...], allowed: set[int] | None = None) -> int:
        for sl in slot_order:
            pool = self.slot_pools.get(sl, [])
            for idx, ch in enumerate(pool):
                if allowed is None or ch in allowed:
                    return pool.pop(idx)
        raise RuntimeError(f"{self.kit_id}: exhausted free cells in slots {slot_order}")

    def alloc_tile(
        self, tile: Tile8, pal: int, group: str, slot_order: tuple[int, ...], *,
        tile_type: int | None = None, prio: int = 0, allow_flip: bool = True,
        allowed_chars: set[int] | None = None,
        extra_dedup_groups: tuple[str, ...] = (),
    ) -> str:
        cands = list(self._dedup[group])
        for eg in extra_dedup_groups:
            cands.extend(self._dedup[eg])
        for ch, existing in cands:
            if allowed_chars is not None and ch not in allowed_chars:
                continue
            if tile_type is not None and self.tile_types.get(ch) not in (None, tile_type):
                continue
            flips = ((False, False), (True, False), (False, True), (True, True)) if allow_flip else ((False, False),)
            for fh, fv in flips:
                t = existing
                if fh:
                    t = d6b._hflip_tile(t)
                if fv:
                    t = d6b._vflip_tile(t)
                if t == tile:
                    if tile_type is not None and ch not in self.tile_types:
                        self.tile_types[ch] = tile_type
                    return mck.make_word(ch, pal, int(fh), int(fv), prio=prio)
        ch = self._pop_from(slot_order, allowed=allowed_chars)
        self.sheets[ch >> 6][ch & 0x3F] = [list(r) for r in tile]
        self.allocated_chars.add(ch)
        self._dedup[group].append((ch, [list(r) for r in tile]))
        if tile_type is not None:
            self.tile_types[ch] = tile_type
        return mck.make_word(ch, pal, 0, 0, prio=prio)


def _crop_sheet(
    im: Image.Image, x: int, y: int, tw: int, th: int,
    rgb_map: dict[tuple[int, int, int], int], *,
    clean_moss: bool = False, hflip: bool = False, vflip: bool = False,
) -> TileGrid:
    grid = w1._crop_md01(im, x, y, tw, th, rgb_map, clean_moss=clean_moss, hflip=hflip)
    if vflip:
        grid = [[d6b._vflip_tile(grid[th - 1 - ty][tx]) for tx in range(tw)] for ty in range(th)]
    return grid


def _quant_mc01_grandexit(im: Image.Image) -> list[list[Tile8 | None]]:
    """Quantize mc01 [320, 208, 80, 48] South grand archway cleanly."""
    px = im.crop((320, 208, 400, 256)).convert("RGBA").load()
    grid: list[list[Tile8 | None]] = [[None] * 10 for _ in range(6)]
    for ty in range(6):
        for tx in range(10):
            t: Tile8 = [[0] * 8 for _ in range(8)]
            magenta_cnt = 0
            for py in range(8):
                for px_i in range(8):
                    r, g, b, a = px[tx * 8 + px_i, ty * 8 + py]
                    if a < 128 or (r > 235 and g < 20 and b > 235):
                        magenta_cnt += 1
                        t[py][px_i] = 1
                    else:
                        if (r, g, b) in MC01_DOOR_RGB:
                            t[py][px_i] = MC01_DOOR_RGB[(r, g, b)]
                        else:
                            lum = 0.299 * r + 0.587 * g + 0.114 * b
                            t[py][px_i] = (
                                1 if lum < 30 else 2 if lum < 60 else 3 if lum < 92 else
                                4 if lum < 126 else 5 if lum < 162 else 6 if lum < 198 else 7
                            )
            # Threshold interior opening (row 0..2 cols 2..7 where full magenta void)
            if magenta_cnt >= 48 or (ty == 5 and tx in (0, 9)):
                grid[ty][tx] = None
            else:
                grid[ty][tx] = t
    # Rows 0..1 center (threshold path into doorway) bleed floor naturally via $FFFF
    for ty in (0, 1):
        for tx in range(2, 8):
            grid[ty][tx] = None
    return grid


def _build_corner_grid_w2b(
    hor: TileGrid, ver: TileGrid, seams: list[Tile8], *,
    east: bool, south: bool, concave: bool,
) -> list[list[Tile8]]:
    """Build 4x4 Tile8 corner grid matching d6b._wall_motifs miter orientation."""
    grid: list[list[Tile8]] = [[None] * 4 for _ in range(4)]  # type: ignore[list-item]
    for y in range(4):
        for x in range(4):
            u = 3 - x if east else x
            v = 3 - y if south else y
            if u == v:
                grid[y][x] = seams[u]
            elif (u > v) == concave:
                grid[y][x] = hor[y][x % 2]
            else:
                grid[y][x] = ver[y % 2][x]
    return grid


def _emit_corner_group(
    alloc: StrictAllocator,
    words: dict[str, list[str]],
    west_specs: list[tuple[str, str, TileGrid, TileGrid, list[Tile8], bool, bool]],
    pal: int,
    slots: tuple[int, ...],
    allowed: set[int] | None,
) -> None:
    """Allocate West 4x4 mitered corners and mirror them horizontally to East counterparts."""
    for w_cid, e_cid, hor, ver, seams, south, concave in west_specs:
        cgrid = _build_corner_grid_w2b(hor, ver, seams, east=False, south=south, concave=concave)
        cw = [
            alloc.alloc_tile(
                cgrid[row][col], pal, "wall", slots,
                tile_type=_corner_tile_type(w_cid, row, col, False, south),
                allowed_chars=allowed,
            )
            for col in range(4) for row in range(4)
        ]
        words[w_cid] = cw
        words[e_cid] = [mck.flip_word(cw[(3 - col) * 4 + row], fh=True) for col in range(4) for row in range(4)]


def _corner_tile_type(cid: str, row: int, col: int, east: bool, south: bool) -> int:
    """Return $00 for walkable inner-lip corner cells per audit_wall_kit_combos R1."""
    r_lip = (row == 0) if south else (row == 3)
    c_lip = (col == 0) if east else (col == 3)
    is_inner = cid in ("104", "105", "106", "107", "10C", "10D", "10E", "10F")
    return 0x00 if (r_lip or c_lip if is_inner else r_lip and c_lip) else 0x01


def _compact_lower_ledges(wn: TileGrid, ws: TileGrid, ww: TileGrid, we: TileGrid) -> tuple[TileGrid, TileGrid, TileGrid, TileGrid]:
    """Derive 4-tile lower ledges reusing upper inner tiles so Pal 4 handles shading cleanly."""
    full_ln, full_ls, full_lw, full_le = w1._build_lower_ledges(wn, ws, ww, we)
    ln = [[full_ln[r][c] if r == 3 else wn[r][c] for c in range(2)] for r in range(4)]
    ls = [[full_ls[r][c] if r == 0 else ws[r][c] for c in range(2)] for r in range(4)]
    lw = [[full_lw[r][c] if c == 3 else ww[r][c] for c in range(4)] for r in range(2)]
    le = [[full_le[r][c] if c == 0 else we[r][c] for c in range(4)] for r in range(2)]
    return ln, ls, lw, le


def _build_walls_for_kit(
    alloc: StrictAllocator,
    wn: TileGrid, ws: TileGrid, ww: TileGrid, we: TileGrid,
    wall_slots: tuple[int, ...],
    floor_pal_idx: int,
    *,
    allowed_wall_chars: set[int] | None = None,
    include_lower_and_diags: bool = True,
    include_lower_diags: bool = True,
    trim_tile_type: int = 0x01,
    trim_tile: Tile8 | None = None,
) -> dict[str, list[str]]:
    ln, ls, lw, le = _compact_lower_ledges(wn, ws, ww, we)
    floor_tile = [[3] * 8 for _ in range(8)]
    outer_t, inner_t, diags, _ = d6b._wall_motifs(wn, ws, ww, floor_tile)
    l_outer_t, l_inner_t, l_diags, _ = d6b._wall_motifs(ln, ls, lw, floor_tile)

    def reg_block(grid: TileGrid, pal: int, tt_fn, *, col_major: bool = True, extra_slots: tuple[int, ...] = wall_slots, allowed: set[int] | None = allowed_wall_chars) -> list[str]:
        th, tw = len(grid), len(grid[0])
        out = []
        a_rng = range(tw) if col_major else range(th)
        b_rng = range(th) if col_major else range(tw)
        for a in a_rng:
            for b in b_rng:
                r, c = (b, a) if col_major else (a, b)
                out.append(alloc.alloc_tile(
                    grid[r][c], pal, "wall", extra_slots,
                    tile_type=tt_fn(r, c), allowed_chars=allowed,
                ))
        return out

    words: dict[str, list[str]] = {}
    words["001"] = reg_block(wn, 5, lambda r, c: 0x00 if r == 3 else 0x01, col_major=True)
    words["002"] = reg_block(ws, 5, lambda r, c: 0x00 if r == 0 else 0x01, col_major=True)
    words["061"] = reg_block(ww, 5, lambda r, c: 0x00 if c == 3 else 0x01, col_major=False)
    words["062"] = reg_block(we, 5, lambda r, c: 0x00 if c == 0 else 0x01, col_major=False)

    # 034/071 are vanilla carpet trim: floor in rooms that use it as a dais rim (D3 $56
    # Meadow Blade chest), so kits with such rooms pass trim_tile_type=0x00.
    trim = trim_tile if trim_tile is not None else [[4] * 8 for _ in range(8)]
    trim_word = alloc.alloc_tile(trim, 5, "wall", wall_slots, tile_type=trim_tile_type, allowed_chars=allowed_wall_chars)
    words["034"] = [trim_word]
    words["071"] = [trim_word]

    # Upper 4x4 outer & inner corners (100..107)
    _emit_corner_group(alloc, words, [
        ("100", "102", wn, ww, outer_t[0], False, True),
        ("101", "103", ws, ww, outer_t[1], True,  True),
        ("104", "106", wn, ww, inner_t[0], False, False),
        ("105", "107", ws, ww, inner_t[1], True,  False),
    ], 5, wall_slots, allowed_wall_chars)

    if include_lower_and_diags:
        # Place lower ledges + 108..10F + 009..014 in secondary slots if wall_slots are tight
        sec_slots = tuple(s for s in (1, 3, 2, 0) if s in alloc.slot_sources)
        words["003"] = reg_block(ln, 4, lambda r, c: 0x00 if r == 3 else (0x28 if r == 2 else 0x01), col_major=True, extra_slots=sec_slots, allowed=None)
        words["004"] = reg_block(ls, 4, lambda r, c: 0x00 if r == 0 else (0x28 if r == 1 else 0x01), col_major=True, extra_slots=sec_slots, allowed=None)
        words["063"] = reg_block(lw, 4, lambda r, c: 0x00 if c == 3 else (0x2A if c == 2 else 0x01), col_major=False, extra_slots=sec_slots, allowed=None)
        words["064"] = reg_block(le, 4, lambda r, c: 0x00 if c == 0 else (0x2A if c == 1 else 0x01), col_major=False, extra_slots=sec_slots, allowed=None)

        _emit_corner_group(alloc, words, [
            ("108", "10A", ln, lw, l_outer_t[0], False, True),
            ("109", "10B", ls, lw, l_outer_t[1], True,  True),
            ("10C", "10E", ln, lw, l_inner_t[0], False, False),
            ("10D", "10F", ls, lw, l_inner_t[1], True,  False),
        ], 4, sec_slots, None)

        diag_tts = (0x01, 0x01, 0x18, 0x10, 0x00)
        upper_d = [
            alloc.alloc_tile(diags[0], 7, "wall", sec_slots, tile_type=diag_tts[0]),
            alloc.alloc_tile(diags[1], 5, "wall", sec_slots, tile_type=diag_tts[1]),
            alloc.alloc_tile(diags[2], 5, "wall", sec_slots, tile_type=diag_tts[2]),
            alloc.alloc_tile(diags[3], 5, "wall", sec_slots, tile_type=diag_tts[3]),
            alloc.alloc_tile(diags[4], floor_pal_idx, "wall", sec_slots, tile_type=diag_tts[4]),
        ]
        diag_groups = [
            (("009", "00A", "00B", "00C"), upper_d),
            (("00D", "00E", "00F", "010"), upper_d),
        ]
        if include_lower_diags:
            lower_d = [
                upper_d[0],
                alloc.alloc_tile(diags[1], 4, "wall", sec_slots, tile_type=diag_tts[1]),
                alloc.alloc_tile(diags[2], 4, "wall", sec_slots, tile_type=diag_tts[2]),
                alloc.alloc_tile(diags[3], 4, "wall", sec_slots, tile_type=diag_tts[3]),
                upper_d[4],
            ]
            diag_groups.append((("011", "012", "013", "014"), lower_d))
        for grp_ids, bdw in diag_groups:
            words[grp_ids[0]] = list(bdw)
            words[grp_ids[1]] = [mck.flip_word(w, fv=True) for w in reversed(bdw)]
            words[grp_ids[2]] = [mck.flip_word(w, fh=True) for w in bdw]
            words[grp_ids[3]] = [mck.flip_word(w, fh=True, fv=True) for w in reversed(bdw)]

    return words


def _insert_2x2(base: TileGrid, center: TileGrid, r0: int, c0: int) -> list[list[Tile8 | None]]:
    out: list[list[Tile8 | None]] = [[d6b._clone_tile(t) for t in row] for row in base]
    for dr in range(2):
        for dc in range(2):
            out[r0 + dr][c0 + dc] = d6b._clone_tile(center[dr][dc])
    return out


def _make_passage(base: TileGrid, hole_cells: set[tuple[int, int]], shadow_cells: set[tuple[int, int]]) -> list[list[Tile8 | None]]:
    out: list[list[Tile8 | None]] = [[d6b._clone_tile(t) for t in row] for row in base]
    for r, c in hole_cells:
        out[r][c] = None
    for r, c in shadow_cells:
        out[r][c] = [[1 if py < 4 else 2 for _ in range(8)] for py in range(8)]
    return out


def _encode_stamps(
    alloc: StrictAllocator,
    prefix: str,
    stamps_raw: dict[str, tuple[list[list[Tile8 | None]], int]],
    door_slots: tuple[int, ...],
    wall_slots: tuple[int, ...],
    *,
    passage_slots: tuple[int, ...] | None = None,
    allowed_door_chars: set[int] | None = None,
    allowed_passage_chars: set[int] | None = None,
    extra_dedup_groups: tuple[str, ...] = (),
) -> tuple[dict[str, dict[str, Any]], dict[str, list[str]]]:
    stamps_json: dict[str, dict[str, Any]] = {}
    stamps_asm: dict[str, list[str]] = {}
    for sname, (grid, pal) in stamps_raw.items():
        w, h = len(grid[0]), len(grid)
        words: list[str] = []
        is_pass = sname.startswith("Passage_") and passage_slots is not None
        for r in range(h):
            for c in range(w):
                cell = grid[r][c]
                if cell is None:
                    words.append("FFFF")
                elif pal == 5:
                    word = alloc.alloc_tile(
                        cell, 5, "wall", wall_slots, prio=0,
                        allowed_chars=allowed_door_chars,
                    )
                    words.append(word.lstrip("$"))
                else:
                    is_outer_coping = (
                        (sname.endswith("_N") and r == 0)
                        or (sname.endswith("_S") and r == h - 1)
                        or (sname.endswith("_W") and c == 0)
                        or (sname.endswith("_E") and c == w - 1)
                    )
                    slots = passage_slots if is_pass else door_slots
                    grp = "passage" if is_pass else "door"
                    allow = allowed_passage_chars if is_pass else allowed_door_chars
                    word = alloc.alloc_tile(
                        cell, 2, grp, slots, prio=1 if is_outer_coping else 0,
                        allowed_chars=allow,
                        extra_dedup_groups=extra_dedup_groups,
                    )
                    words.append(word.lstrip("$"))
        label = f"{prefix}_{sname}"
        stamps_json[label] = {"width": w, "height": h, "words": words}
        stamps_asm[label] = words
    return stamps_json, stamps_asm


def _write_kit_files(
    kit_id: str, profile_name: str, inventory_id: str, note: str,
    rooms: tuple[int, ...], base_blockset: int | None, base_palette: int, copy_offset: int,
    sync_style: int, stream_bank: int, stream_slice: int | None,
    alloc: StrictAllocator | None,
    slot_sources: dict[int, int] | None,
    sync_streams: list[dict[str, str]] | None,
    in_place_chars: list[int],
    tile_types: dict[int, int],
    pal_splices: list[dict[str, Any]],
    words_classes: dict[str, list[str]],
    door_frames_meta: dict[str, Any],
    rom: bytes,
) -> int:
    sheets_meta: list[dict[str, Any]] = []
    lz2_bytes = 0
    if alloc is not None and slot_sources:
        for slot in sorted(slot_sources):
            tiles = alloc.sheets[slot]
            txt_name = f"{kit_id}.slot{slot}.txt"
            lz2_name = f"{kit_id}.slot{slot}.lz2"
            (KITS_DIR / txt_name).write_text(mck.tiles_to_txt(tiles), encoding="utf-8")
            raw_3bpp = mck.tiles_to_3bpp_bytes(tiles)
            comp = lz2.compress_optimal(raw_3bpp)
            (KITS_DIR / lz2_name).write_bytes(comp)
            lz2_bytes += len(comp)
            sheets_meta.append({
                "slot": slot,
                "sheet": None,
                "remap_from": f"0x{slot_sources[slot]:02X}",
                "copy_of": f"0x{slot_sources[slot]:02X}",
                "source": txt_name,
                "decoded_sha256": hashlib.sha256(raw_3bpp).hexdigest(),
            })

    rom_sha = hashlib.sha256(rom).hexdigest()
    kit_doc: dict[str, Any] = {
        "kit": kit_id,
        "inventory_id": inventory_id,
        "verdict": "routed",
        "profile": profile_name,
        "stream_bank": f"0x{stream_bank:02X}",
        **({"stream_slice": stream_slice} if stream_slice is not None else {}),
        "sync_style": f"0x{sync_style:02X}",
        "source_rom_sha256": rom_sha,
        "origin_rom_sha256": rom_sha,
        "base_rom_sha256": rom_sha,
        "rooms": [f"{r:03X}" for r in rooms],
        "base_blockset": f"0x{base_blockset:02X}" if base_blockset is not None else None,
        "base_palette": f"0x{base_palette:02X}",
        "private_row": None,
        "sheets": sheets_meta,
        **({"sync_streams": sync_streams} if sync_streams else {}),
        "char_map": {},
        "in_place": [f"{c:03X}" for c in sorted(in_place_chars)],
        "tile_types": {f"{c:03X}": f"0x{t:02X}" for c, t in sorted(tile_types.items())},
        "palette": None,
        "expanded_palette": {
            "copy_of": f"0x{base_palette:02X}",
            "copy_offset": f"0x{copy_offset:04X}",
            "splices": pal_splices,
        },
        "blocked": [],
        "free_chars_left": 0 if alloc is None else sum(len(p) for p in alloc.slot_pools.values()),
        "note": note,
        "classes": sorted(words_classes.keys()),
        "door_frames": door_frames_meta,
    }
    (KITS_DIR / f"{kit_id}.kit.json").write_text(json.dumps(kit_doc, indent=1) + "\n", encoding="utf-8")

    words_doc = {
        "profile": profile_name,
        "source_rom_sha256": rom_sha,
        "base_rom_sha256": rom_sha,
        "reference_rom_sha256": None,
        "note": note,
        "classes": words_classes,
    }
    (WALL_PROFILES_DIR / f"{kit_id}.words.json").write_text(json.dumps(words_doc, indent=1) + "\n", encoding="utf-8")
    return lz2_bytes


def _write_dfr1_pair(
    dfr_subdir: str, json_name: str, asm_name: str,
    material: str, room_styles: list[str],
    pattern_org: int, pattern_end: int, bank: int,
    prefix: str, lookup_local: str,
    stamps_json: dict[str, dict[str, Any]], stamps_asm: dict[str, list[str]],
    native_offsets: dict[str, str],
    *, grand_exit_label: str | None = None,
) -> int:
    dfr_dir = MC_KITS_DIR / dfr_subdir
    dfr_dir.mkdir(parents=True, exist_ok=True)
    # Inter-room stairs: the kit's own Passage_N frame around the vanilla stair
    # interiors (the md01 stair crops read as a flat slab / mismatched jambs).
    # The crop tiles stay allocated so tile numbering is unchanged.
    pas_l, up_l, dn_l = f"{prefix}_Passage_N", f"{prefix}_StairUp_N", f"{prefix}_StairDown_N"
    if pas_l in stamps_asm and up_l in stamps_asm and dn_l in stamps_asm:
        up_w, dn_w = imc.vanilla_stair_words(stamps_asm[pas_l])
        for lab, words in ((up_l, up_w), (dn_l, dn_w)):
            stamps_asm[lab] = words
            stamps_json[lab] = {**stamps_json[lab], "words": words}
    native_patterns: dict[str, str] = {}
    for off_hex, base_stamp in native_offsets.items():
        # Alias Steelshutter_* directly to Shutter_* to save 192 B/set cleanly
        norm = base_stamp.replace("Steelshutter_", "Shutter_")
        if f"{prefix}_{norm}" in stamps_asm:
            native_patterns[off_hex] = f"{prefix}_{norm}"

    doc: dict[str, Any] = {
        "format_version": 1,
        "material": material,
        "room_styles": room_styles,
        "placement": "native_door",
        "coordinate_unit": "tile8",
        "floor_word": "FFFF",
        "regular_faces": {
            "N": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, 2]},
            "S": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, -2]},
            "W": {"origin": [0, -1], "size": [4, 6], "floor_sample": [2, 0]},
            "E": {"origin": [0, -1], "size": [4, 6], "floor_sample": [-2, 0]},
        },
        **({"south_fancy_exit": {
            "door_type": "0A",
            "stamp": f"{prefix}_Grandexit_S",
            "origin": [-3, -2],
            "size": [10, 6],
        }} if grand_exit_label else {}),
        "native_patterns": native_patterns,
        "stamps": stamps_json,
    }
    (dfr_dir / json_name).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")

    lines = [
        f"; Generated {material} DFR1 stamps & lookup (Bank ${bank:02X}).",
        "",
        "pushpc",
        f"org ${pattern_org:06X}",
        "",
    ]
    total_bytes = 0
    for slabel, swords in stamps_asm.items():
        w = stamps_json[slabel]["width"]
        lines.append(f"{slabel}:")
        for r_off in range(0, len(swords), w):
            lines.append("  dw " + ", ".join(f"${sw}" for sw in swords[r_off:r_off + w]))
        total_bytes += len(swords) * 2
    lines.append(f"{lookup_local}:")
    for off_hex, slabel in native_patterns.items():
        lines.append(f"  dw ${off_hex}, {slabel}")
        total_bytes += 4
    lines.append("  dw $FFFF")
    total_bytes += 2
    lines.extend([
        f'assert pc() <= ${pattern_end:06X}, "{asm_name} exceeded ${pattern_org:06X}-${pattern_end - 1:06X}"',
        "pullpc",
        "",
    ])
    (dfr_dir / asm_name).write_text("\n".join(lines), encoding="utf-8")
    return total_bytes


def _export_editable_asset(
    manifest: dict[str, Any], asset_id: str, label: str,
    sheets: dict[int, list[Tile8]], slot_order: list[int],
    walls_ramp: list[str], doors_ramp: list[str], lower_ramp: list[str],
    stream_bank: int,
) -> None:
    sheet_h = 32 * len(slot_order)
    grid = ysync.kit.new_grid(128, sheet_h, 0)
    pages_meta = []
    for idx, sl in enumerate(slot_order):
        for t_idx in range(64):
            tx, ty = t_idx % 16, idx * 4 + (t_idx // 16)
            tile = sheets[sl][t_idx]
            for py in range(8):
                grid[ty * 8 + py][tx * 8:tx * 8 + 8] = list(tile[py])
        pages_meta.append({
            "offset": idx * 2048,
            "hex": f"0x{idx * 2048:04X}",
            "palette": "doors" if sl in (0, 2, 5) else "primary",
            "label": f"Slot {sl} — {asset_id}",
        })
    raw_4bpp = ysync.kit.encode_yaze_4bpp_sheet(grid)
    out_dir = REPO / f"Data/graphics/editable/mc_kits/{asset_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    bin_rel = f"Data/graphics/editable/mc_kits/{asset_id}/{asset_id}_yaze_4bpp.bin"
    png_rel = f"Data/graphics/editable/mc_kits/{asset_id}/{asset_id}_editable.png"
    pal_rel = f"Data/graphics/editable/mc_kits/{asset_id}/walls_row5.pal"
    doors_rel = f"Data/graphics/editable/mc_kits/{asset_id}/doors_row2.pal"
    lower_rel = f"Data/graphics/editable/mc_kits/{asset_id}/lower_row4.pal"
    (REPO / bin_rel).write_bytes(raw_4bpp)

    pal_p = swk.make_pal16([int(w.lstrip("$"), 16) for w in walls_ramp])
    pal_d = swk.make_pal16([int(w.lstrip("$"), 16) for w in doors_ramp])
    pal_l = swk.make_pal16([int(w.lstrip("$"), 16) for w in lower_ramp])
    (REPO / pal_rel).write_bytes(ysync.kit.encode_bgr555_pal(pal_p))
    (REPO / doors_rel).write_bytes(ysync.kit.encode_bgr555_pal(pal_d))
    (REPO / lower_rel).write_bytes(ysync.kit.encode_bgr555_pal(pal_l))

    entry = {
        "id": asset_id,
        "category": "dungeon_kits",
        "label": label,
        "compiled_4bpp": bin_rel,
        "compiled_extra": [],
        "editable_png": png_rel,
        "yaze_4bpp_bin": bin_rel,
        "yaze_pal": pal_rel,
        "companion_pals": {"doors": doors_rel, "lower": lower_rel},
        "generator_script": "Scripts/Generate/build_wave2b_dungeon_kits.py",
        "sync_command": f"python3 Scripts/Generate/sync_yaze_editable_art.py --import {asset_id} --from-png",
        "palette_spec": {
            "primary": f"{asset_id}_row5",
            "bgr555_words": pal_p,
            "secondary": {"doors": pal_d, "lower": pal_l},
            "label": label,
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "linear_4bpp",
            "sheet_width": 128,
            "sheet_height": sheet_h,
            "compiled_bytes": 2048 * len(slot_order),
            "pages": pages_meta,
        },
        "guardrails": {
            "max_bytes": 2048 * len(slot_order),
            "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
            "dma_budget": f"{len(slot_order)}x 3BPP Bank-${stream_bank:02X} WallSel_RemapBg sheets",
            "strict_gutters": True,
        },
    }
    swk.upsert_manifest_asset(manifest, entry)
    ysync.export_asset(entry, root=REPO)


def _restore_caldera_walls(
    alloc: StrictAllocator, template: StrictAllocator, template_words: dict[str, list[str]],
) -> dict[str, list[str]]:
    """Use the approved boulder pixels and preserve the collision at each wall cell."""
    name = "shrine_power_earth_boulders"
    source = REPO / "Data/graphics/editable/mc_kits" / name
    patterns = json.loads((source / f"{name}.words.json").read_text())["classes"]
    if set(template_words) - {"034", "071"} != set(patterns):
        raise ValueError("S2 boulder classes and wall collision template differ")
    pages = {}
    for page in (1, 2, 3):
        grid = sheet_codec.text_to_grid((source / f"{name}.slot{page}.txt").read_text())
        pages[page] = swk.grid32_to_tiles64(grid, 0)

    result = {}
    for cls, original in template_words.items():
        # $034 and $071 are the consolidation's solid coping filler.
        donor_words = patterns.get(cls, original)
        source_tiles = pages if cls in patterns else template.sheets
        if len(donor_words) != len(original):
            raise ValueError(f"S2 wall class ${cls} changed dimensions")
        result[cls] = []
        for donor_word, original_word in zip(donor_words, original):
            donor = mck.parse_word(donor_word)
            native = mck.parse_word(original_word)
            tile = source_tiles[(donor & 0x3FF) // 64][donor & 63]
            if donor & 0x4000:
                tile = d6b._hflip_tile(tile)
            if donor & 0x8000:
                tile = d6b._vflip_tile(tile)
            result[cls].append(alloc.alloc_tile(
                tile, (donor >> 10) & 7, "wall", (1, 3),
                tile_type=template.tile_types[native & 0x3FF], prio=(native >> 13) & 1,
            ))
    return result


def _caldera_doors(
    state_stamps: dict[str, tuple[list[list[Tile8 | None]], int]],
) -> dict[str, tuple[list[list[Tile8 | None]], int]]:
    """Apply the ex24 rounded casing and md04 key plates at the existing DFR1 anchors."""
    import build_shrine_power_redrock_kit as caldera

    ramp = [mck.bgr555_to_rgb(mck.parse_word(w)) for w in S2_DOORS]
    with Image.open(caldera.MC_STYLE_DIR / "minish_example_24.png") as image:
        ex24 = image.convert("RGB")
    with Image.open(caldera.MC_STYLE_DIR / "minish_dungeon_04.png") as image:
        md04 = image.convert("RGB")
    # Mirror the casing only. Lock plates and stair treads stay upright on every face.
    faces = {
        "N": mck.crop_tiles(ex24, 208, 16, 6, 4, ramp),
        "S": mck.crop_tiles(ex24, 208, 16, 6, 4, ramp, vflip=True),
        "W": mck.crop_tiles(ex24, 272, 80, 4, 6, ramp, hflip=True),
        "E": mck.crop_tiles(ex24, 272, 80, 4, 6, ramp),
    }
    keys = {
        "N": mck.crop_iron_tiles(md04, 352, 144, 2, 2, preserve_bright_keyhole=True),
        "W": mck.crop_iron_tiles(md04, 464, 96, 2, 2, preserve_bright_keyhole=True),
    }
    keys["S"] = keys["N"]
    keys["E"] = [[d6b._hflip_tile(t) for t in reversed(row)] for row in keys["W"]]
    center = {"N": (2, 2), "S": (0, 2), "W": (2, 2), "E": (2, 0)}
    result = {}
    for name, (state, pal) in state_stamps.items():
        face = name.rsplit("_", 1)[1]
        r0, c0 = center[face]
        rounded = w1._mask_md01_door_corners(faces[face], face)
        for dr in range(2):
            for dc in range(2):
                rounded[r0 + dr][c0 + dc] = (
                    keys[face][dr][dc] if name.startswith("Key_") else state[r0 + dr][c0 + dc]
                )
        result[name] = rounded, pal
    return result


def build_all(rom: bytes, *, write: bool) -> dict[str, Any]:
    mc01 = Image.open(w1._donor_path("interiors_catalog.json", "_MC Style/minish_castle_01.png")).convert("RGB")
    md01 = Image.open(w1._donor_path("dungeons_catalog.json", "minish_dungeon_01.png")).convert("RGB")

    results: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # 1. D3 CASTLE (Main $92, Castle/HC $93, Throne $8A) — Slots 0, 1, 2
    # ------------------------------------------------------------------
    castle_slots = {0: 0x00, 1: 0x01, 2: 0x10}
    castle_floors = gwp.floor_chars(rom, list(D3_MAIN_ROOMS + D3_HC_ROOMS + D3_THRONE_ROOMS))
    castle_pools = {
        sl: [
            c for c in range(sl * 0x40, (sl + 1) * 0x40)
            if c not in D3_CASTLE_PROTECTED[sl] and c not in castle_floors
        ]
        for sl in (0, 1, 2)
    }
    castle_alloc = StrictAllocator("d3_kalyxo_main", rom, castle_slots, castle_pools)

    c_wn = _crop_sheet(mc01, 224, 32, 2, 4, MC01_WALL_RGB)
    c_ws = _crop_sheet(mc01, 192, 32, 2, 4, MC01_WALL_RGB)
    c_ww = _crop_sheet(mc01, 192, 96, 4, 2, MC01_WALL_RGB)
    c_we = _crop_sheet(mc01, 192, 96, 4, 2, MC01_WALL_RGB, hflip=True)
    c_words = _build_walls_for_kit(
        castle_alloc, c_wn, c_ws, c_ww, c_we, (1, 2, 0), floor_pal_idx=3,
        include_lower_diags=False, trim_tile_type=0x00,
    )

    # Castle doors: genuine minish_castle_01.png crimson arched doors + upright locks/bars + Grandexit_S
    c_kn = w1._mask_md01_door_corners(_crop_sheet(mc01, 320, 128, 6, 4, MC01_DOOR_RGB), "N")
    c_ks_raw = _crop_sheet(mc01, 320, 128, 6, 4, MC01_DOOR_RGB, vflip=True)
    c_keyhole_upright = _crop_sheet(mc01, 336, 144, 2, 2, MC01_DOOR_RGB)
    c_ks = w1._mask_md01_door_corners(_insert_2x2(c_ks_raw, c_keyhole_upright, 0, 2), "S")  # type: ignore[arg-type]
    c_kw = w1._mask_md01_door_corners(_crop_sheet(mc01, 448, 160, 4, 6, MC01_DOOR_RGB), "W")
    c_ke = w1._mask_md01_door_corners(_crop_sheet(mc01, 448, 160, 4, 6, MC01_DOOR_RGB, hflip=True), "E")

    c_bigkey = w1._crop_md01(md01, 432, 168, 2, 2, w1.MD01_DOOR_RGB, clean_moss=True)
    c_shut_ns = mck.crop_iron_tiles(md01, 400, 0, 2, 2, preserve_bright_keyhole=False)
    c_shut_we = mck.crop_iron_tiles(md01, 384, 0, 2, 2, preserve_bright_keyhole=False)
    c_stn_in = w1._crop_md01(md01, 368, 176, 2, 2, w1.MD01_DOOR_RGB, clean_moss=True)
    c_std_in = w1._crop_md01(md01, 368, 208, 2, 2, w1.MD01_DOOR_RGB, clean_moss=True)
    c_stn = _insert_2x2(c_kn, c_stn_in, 2, 2)  # type: ignore[arg-type]
    c_std = _insert_2x2(c_kn, c_std_in, 2, 2)  # type: ignore[arg-type]

    c_sn = [[d6b._clone_tile(c_wn[r][col % 2]) for col in range(6)] for r in range(4)]
    c_ss = [[d6b._clone_tile(c_ws[r][col % 2]) for col in range(6)] for r in range(4)]
    c_sw = [[d6b._clone_tile(c_ww[r % 2][col]) for col in range(4)] for r in range(6)]
    c_se = [[d6b._hflip_tile(t) for t in reversed(row)] for row in c_sw]
    # Use hflip+vflip symmetric branched fissure for Sealed_W/E/N/S & Blasted_W/E
    ct_tl = [(2, 2), (3, 2), (3, 3), (4, 4), (5, 4), (5, 5), (6, 5), (6, 6), (7, 6), (7, 7), (4, 6), (5, 7), (6, 7)]
    ct_tr = [(7 - x, y) for (x, y) in ct_tl]

    def with_cracks_we(grid: TileGrid) -> list[list[Tile8 | None]]:
        out: list[list[Tile8 | None]] = [[d6b._clone_tile(t) for t in row] for row in grid]
        out[2][1] = d6b._paint_cracks(out[2][1], ct_tl)  # type: ignore[arg-type]
        out[2][2] = d6b._paint_cracks(out[2][2], ct_tr)  # type: ignore[arg-type]
        out[3][1] = d6b._vflip_tile(out[2][1])  # type: ignore[arg-type]
        out[3][2] = d6b._vflip_tile(out[2][2])  # type: ignore[arg-type]
        return out

    def with_blast_we(grid: TileGrid) -> list[list[Tile8 | None]]:
        raw = d6b._carve_blast_hole(grid, "W")
        raw[3][1] = d6b._vflip_tile(raw[2][1])  # type: ignore[arg-type]
        raw[3][2] = d6b._vflip_tile(raw[2][2])  # type: ignore[arg-type]
        return raw

    def with_cracks(grid: TileGrid, r0: int, c0: int) -> list[list[Tile8 | None]]:
        out: list[list[Tile8 | None]] = [[d6b._clone_tile(t) for t in row] for row in grid]
        ct_bl = [(x, 7 - y) for (x, y) in ct_tl]
        ct_br = [(7 - x, 7 - y) for (x, y) in ct_tl]
        out[r0][c0] = d6b._paint_cracks(out[r0][c0], ct_tl)  # type: ignore[arg-type]
        out[r0][c0 + 1] = d6b._paint_cracks(out[r0][c0 + 1], ct_tr)  # type: ignore[arg-type]
        out[r0 + 1][c0] = d6b._paint_cracks(out[r0 + 1][c0], ct_bl)  # type: ignore[arg-type]
        out[r0 + 1][c0 + 1] = d6b._paint_cracks(out[r0 + 1][c0 + 1], ct_br)  # type: ignore[arg-type]
        return out

    c_bw = with_blast_we(c_sw)
    c_be = [[None if t is None else d6b._hflip_tile(t) for t in reversed(row)] for row in c_bw]
    c_crw = with_cracks_we(c_sw)
    c_cre = [[None if t is None else d6b._hflip_tile(t) for t in reversed(row)] for row in c_crw]

    # Doors draw on the lavender wall row (Pal 5), not the tan Pal 2 row (scawful 2026-12-01:
    # "door palette all wrong"; "revert the palette to the lavender for the doors").
    D3_CASTLE_DOOR_PAL = 5
    c_stamps_raw: dict[str, tuple[list[list[Tile8 | None]], int]] = {
        "Passage_N": (_make_passage(c_kn, {(3, 2), (3, 3)}, {(2, 2), (2, 3)}), D3_CASTLE_DOOR_PAL),  # type: ignore[arg-type]
        "Passage_S": (_make_passage(c_ks, {(0, 2), (0, 3)}, {(1, 2), (1, 3)}), D3_CASTLE_DOOR_PAL),  # type: ignore[arg-type]
        "Passage_W": (_make_passage(c_kw, {(2, 3), (3, 3)}, {(2, 2), (3, 2)}), D3_CASTLE_DOOR_PAL),  # type: ignore[arg-type]
        "Passage_E": (_make_passage(c_ke, {(2, 0), (3, 0)}, {(2, 1), (3, 1)}), D3_CASTLE_DOOR_PAL),  # type: ignore[arg-type]
        "Key_W": (c_kw, D3_CASTLE_DOOR_PAL), "Key_E": (c_ke, D3_CASTLE_DOOR_PAL),
        "Bigkey_N": (_insert_2x2(c_kn, c_bigkey, 2, 2), D3_CASTLE_DOOR_PAL),  # type: ignore[arg-type]
        "Shutter_N": (_insert_2x2(c_kn, c_shut_ns, 2, 2), D3_CASTLE_DOOR_PAL),  # type: ignore[arg-type]
        "Shutter_S": (_insert_2x2(c_ks, c_shut_ns, 0, 2), D3_CASTLE_DOOR_PAL),  # type: ignore[arg-type]
        "Shutter_W": (_insert_2x2(c_kw, c_shut_we, 2, 2), D3_CASTLE_DOOR_PAL),  # type: ignore[arg-type]
        "Shutter_E": (_insert_2x2(c_ke, c_shut_we, 2, 0), D3_CASTLE_DOOR_PAL),  # type: ignore[arg-type]
        "StairUp_N": (c_stn, D3_CASTLE_DOOR_PAL),  # type: ignore[dict-item]
        "StairDown_N": (c_std, D3_CASTLE_DOOR_PAL),  # type: ignore[dict-item]
        "Grandexit_S": (_quant_mc01_grandexit(mc01), D3_CASTLE_DOOR_PAL),
        "Sealed_W": (c_crw, 5), "Sealed_E": (c_cre, 5),
        "Blasted_W": (c_bw, 5), "Blasted_E": (c_be, 5),
    }
    c_stamps_json, c_stamps_asm = _encode_stamps(
        castle_alloc, "D3CastleArt", c_stamps_raw, (0, 1, 2), (1, 2, 0),
    )

    castle_splices = [
        # Row 2 = the wall ramp: banner/window frames match the lavender walls (scawful 2026-12-01).
        {"first": 0, "words": D3_CASTLE_WALLS},
        {"first": 8, "words": D3_CASTLE_WALLS},
        {"first": 38, "words": D3_CASTLE_LOWER},
        {"first": 53, "words": D3_CASTLE_WALLS},
        {"first": 88, "words": D3_CASTLE_CEIL},
    ]
    throne_splices = [
        {"first": 5, "words": ["$5EAF", "$4DE8"]},
        {"first": 13, "words": ["$5EAF", "$4DE8"]},
        {"first": 24, "words": ["$4E32", "$4E32"]},
        {"first": 27, "words": ["$3DAE"]},
        {"first": 38, "words": ["$416D", "$2994", "$3A17", "$5AFB", "$6F9E", "$77BE", "$66B6"]},
        {"first": 53, "words": D3_CASTLE_WALLS},
        {"first": 68, "words": ["$20C7", "$290A", "$3D8D", "$66B6", "$2190", "$2A98", "$3F5E"]},
        {"first": 75, "words": ["$20C7", "$290A", "$41AD", "$5632", "$66B7", "$7B5D", "$7FBE"]},
        {"first": 87, "words": ["$3527"]},
        {"first": 88, "words": D3_CASTLE_CEIL},
    ]
    c_dfr_meta = {
        "pattern_lookup": "Oracle_D3CastleDoor_PatternLookup",
        "grand_exit_s": "Oracle_D3CastleArt_Grandexit_S",
        "stair_up_n": "Oracle_D3CastleArt_StairUp_N",
        "stair_down_n": "Oracle_D3CastleArt_StairDown_N",
        "json": "Dungeons/Data/mc_kits/d3_kalyxo_castle/d3_castle_door_frames.json",
    }

    # ------------------------------------------------------------------
    # 2. D3 PRISON ($94/$91) & SEWER ($95/$96) — Shared Slot1/3 DFR1
    # ------------------------------------------------------------------
    def _make_md01_door_dict(wn_g, ws_g, ww_g, we_g, clean_moss: bool) -> dict[str, tuple[list[list[Tile8 | None]], int]]:
        kn = w1._mask_md01_door_corners(w1._crop_md01(md01, 336, 128, 6, 4, w1.MD01_DOOR_RGB, clean_moss=clean_moss), "N")
        ks = w1._mask_md01_door_corners(w1._crop_md01(md01, 432, 128, 6, 4, w1.MD01_DOOR_RGB, clean_moss=clean_moss), "S")
        kw = w1._mask_md01_door_corners(w1._crop_md01(md01, 448, 80, 4, 6, w1.MD01_DOOR_RGB, clean_moss=clean_moss), "W")
        ke = w1._mask_md01_door_corners(w1._crop_md01(md01, 448, 80, 4, 6, w1.MD01_DOOR_RGB, clean_moss=clean_moss, hflip=True), "E")
        bk = w1._crop_md01(md01, 432, 168, 2, 2, w1.MD01_DOOR_RGB, clean_moss=clean_moss)
        sh_ns = mck.crop_iron_tiles(md01, 400, 0, 2, 2, preserve_bright_keyhole=False)
        sh_we = mck.crop_iron_tiles(md01, 384, 0, 2, 2, preserve_bright_keyhole=False)
        stn = _insert_2x2(kn, w1._crop_md01(md01, 368, 176, 2, 2, w1.MD01_DOOR_RGB, clean_moss=clean_moss), 2, 2)
        std = _insert_2x2(kn, w1._crop_md01(md01, 368, 208, 2, 2, w1.MD01_DOOR_RGB, clean_moss=clean_moss), 2, 2)
        sn = [[d6b._clone_tile(wn_g[r][c % 2]) for c in range(6)] for r in range(4)]
        ss = [[d6b._clone_tile(ws_g[r][c % 2]) for c in range(6)] for r in range(4)]
        sw = [[d6b._clone_tile(ww_g[r % 2][c]) for c in range(4)] for r in range(6)]
        se = [[d6b._clone_tile(we_g[r % 2][c]) for c in range(4)] for r in range(6)]
        crw = with_cracks_we(sw)
        cre = [[None if t is None else d6b._hflip_tile(t) for t in reversed(row)] for row in crw]
        bw = with_blast_we(sw)
        be = [[None if t is None else d6b._hflip_tile(t) for t in reversed(row)] for row in bw]
        return {
            "Passage_N": (_make_passage(kn, {(3, 2), (3, 3)}, {(2, 2), (2, 3)}), 2),  # type: ignore[arg-type]
            "Passage_S": (_make_passage(ks, {(0, 2), (0, 3)}, {(1, 2), (1, 3)}), 2),  # type: ignore[arg-type]
            "Passage_W": (_make_passage(kw, {(2, 3), (3, 3)}, {(2, 2), (3, 2)}), 2),  # type: ignore[arg-type]
            "Passage_E": (_make_passage(ke, {(2, 0), (3, 0)}, {(2, 1), (3, 1)}), 2),  # type: ignore[arg-type]
            "Key_N": (kn, 2), "Key_S": (ks, 2), "Key_W": (kw, 2), "Key_E": (ke, 2),
            "Bigkey_N": (_insert_2x2(kn, bk, 2, 2), 2), "Bigkey_S": (_insert_2x2(ks, bk, 0, 2), 2),  # type: ignore[arg-type]
            "Shutter_N": (_insert_2x2(kn, sh_ns, 2, 2), 2), "Shutter_S": (_insert_2x2(ks, sh_ns, 0, 2), 2),  # type: ignore[arg-type]
            "Shutter_W": (_insert_2x2(kw, sh_we, 2, 2), 2), "Shutter_E": (_insert_2x2(ke, sh_we, 2, 0), 2),  # type: ignore[arg-type]
            "StairUp_N": (stn, 2),  # type: ignore[dict-item]
            "StairDown_N": (std, 2),  # type: ignore[dict-item]
            "Sealed_N": (with_cracks(sn, 1, 2), 5), "Sealed_S": (with_cracks(ss, 1, 2), 5),
            "Sealed_W": (crw, 5), "Sealed_E": (cre, 5),
            "Blasted_N": (d6b._carve_blast_hole(sn, "N"), 5), "Blasted_S": (d6b._carve_blast_hole(ss, "S"), 5),
            "Blasted_W": (bw, 5), "Blasted_E": (be, 5),
        }

    # Shared md01 clean masonry walls for Prison & Sewer
    md_wn = w1._crop_md01(md01, 256, 0, 2, 4, w1.MD01_WALL_RGB, clean_moss=True)
    md_ws = w1._crop_md01(md01, 256, 32, 2, 4, w1.MD01_WALL_RGB, clean_moss=True)
    md_ww = w1._crop_md01(md01, 224, 0, 4, 2, w1.MD01_WALL_RGB, clean_moss=True)
    md_we = w1._crop_md01(md01, 192, 0, 4, 2, w1.MD01_WALL_RGB, clean_moss=True)

    # Prison (Slots 0=$0A, 1=$01, 3=$08), Prison 4F (Slots 0=$0A, 3=$08), Sewer (Slots 1=$01, 3=$07; Slot0=$61 untouched):
    # - Prison & Sewer share 35 Slot 3 cells for Upper walls, spilling the last 2 chars to Prison Slot 0 ($0A) and Sewer Slot 3 ($07).
    # - All D3DungeonArt doors (Passage/Key/Shutter/Stairs/Sealed_WE/Blasted_WE) sit identically in shared Slot 1 ($01).
    # - Prison Lower/Diags + Prison 4F Passages (D3Prison4FArt) live purely in Prison Slot 0 ($0A).
    prison_floors = gwp.floor_chars(rom, list(D3_PRISON_01_ROOMS + D3_PRISON_4F_ROOMS))
    sewer_floors = gwp.floor_chars(rom, list(D3_SEWER_12_ROOMS + D3_SEWER_04_ROOMS))
    p_pools = {
        sl: [
            c for c in range(sl * 0x40, (sl + 1) * 0x40)
            if c not in D3_PRISON_NONWALL[sl] and c not in prison_floors
        ]
        for sl in (0, 1, 3)
    }
    s_pools = {
        sl: [
            c for c in range(sl * 0x40, (sl + 1) * 0x40)
            if c not in D3_SEWER_NONWALL[sl] and c not in sewer_floors
        ]
        for sl in (1, 3)
    }
    shared_s1 = set(p_pools[1]) & set(s_pools[1])
    shared_s3 = set(p_pools[3]) & set(s_pools[3])

    prison_alloc = StrictAllocator("d3_kalyxo_prison", rom, {0: 0x0A, 1: 0x01, 3: 0x08}, p_pools)
    sewer_alloc = StrictAllocator("d3_kalyxo_sewer", rom, {1: 0x01, 3: 0x07}, s_pools)

    p_doors_raw = _make_md01_door_dict(md_wn, md_ws, md_ww, md_we, True)
    d3_dung_doors = {
        k: p_doors_raw[k] for k in (
            "Passage_N", "Passage_S", "Passage_W", "Passage_E",
            "Key_N", "Key_S", "Key_W", "Key_E",
            "Shutter_N", "Shutter_S", "Shutter_W", "Shutter_E",
            "StairUp_N", "StairDown_N",
            "Sealed_W", "Sealed_E", "Blasted_W", "Blasted_E",
        )
    }

    p_words = _build_walls_for_kit(
        prison_alloc, md_wn, md_ws, md_ww, md_we, (3,), floor_pal_idx=3,
        allowed_wall_chars=set(p_pools[3]), include_lower_and_diags=False,
    )
    sw_words = _build_walls_for_kit(
        sewer_alloc, md_wn, md_ws, md_ww, md_we, (3,), floor_pal_idx=3,
        allowed_wall_chars=set(s_pools[3]), include_lower_and_diags=False,
    )

    p_stamps_json, p_stamps_asm = _encode_stamps(
        prison_alloc, "D3DungeonArt", d3_dung_doors, (1,), (1,),
        allowed_door_chars=shared_s1,
    )
    sw_stamps_json, sw_stamps_asm = _encode_stamps(
        sewer_alloc, "D3DungeonArt", d3_dung_doors, (1,), (1,),
        allowed_door_chars=shared_s1,
    )
    assert p_stamps_asm == sw_stamps_asm, "Prison vs Sewer DFR1 words diverged!"

    # Add Prison Lower ledges (003/004/063/064/108..10B used by $054/$055) strictly in Slot 3/0 so Slot 1 stays identical to Sewer
    def _add_prison_lower_and_diags(alloc: StrictAllocator, base_w: dict[str, list[str]]) -> dict[str, list[str]]:
        ln, ls, lw, le = _compact_lower_ledges(md_wn, md_ws, md_ww, md_we)
        floor_t = [[3] * 8 for _ in range(8)]
        l_outer_t, _, _, _ = d6b._wall_motifs(ln, ls, lw, floor_t)
        sec = (3, 0)
        al_ch = set(p_pools[0]) | set(p_pools[3])
        out = dict(base_w)
        def reg(g, pal, fn, cm):
            th, tw = len(g), len(g[0])
            res = []
            for a in (range(tw) if cm else range(th)):
                for b in (range(th) if cm else range(tw)):
                    r, c = (b, a) if cm else (a, b)
                    res.append(alloc.alloc_tile(g[r][c], pal, "wall", sec, tile_type=fn(r, c), allowed_chars=al_ch))
            return res
        out["003"] = reg(ln, 4, lambda r, c: 0x00 if r == 3 else (0x28 if r == 2 else 0x01), True)
        out["004"] = reg(ls, 4, lambda r, c: 0x00 if r == 0 else (0x28 if r == 1 else 0x01), True)
        out["063"] = reg(lw, 4, lambda r, c: 0x00 if c == 3 else (0x2A if c == 2 else 0x01), False)
        out["064"] = reg(le, 4, lambda r, c: 0x00 if c == 0 else (0x2A if c == 1 else 0x01), False)
        _emit_corner_group(alloc, out, [
            ("108", "10A", ln, lw, l_outer_t[0], False, True),
            ("109", "10B", ls, lw, l_outer_t[1], True,  True),
        ], 4, sec, al_ch)
        return out

    p_words_full = _add_prison_lower_and_diags(prison_alloc, p_words)
    p4f_doors_raw = {k: p_doors_raw[k] for k in ("Passage_N", "Passage_W", "Passage_E")}
    p4f_stamps_json, p4f_stamps_asm = _encode_stamps(
        prison_alloc, "D3Prison4FArt", p4f_doors_raw, (0, 3), (0, 3),
        allowed_door_chars=set(p_pools[0]) | set(p_pools[3]),
        extra_dedup_groups=("wall",),
    )
    assert prison_alloc.sheets[1] == sewer_alloc.sheets[1], "Prison/Sewer Slot 1 sheets diverged!"
    p4f_classes = {k: v for k, v in p_words.items()}
    sw_words_full = sw_words

    prison_splices = [
        {"first": 0, "words": D3_PRISON_DOORS},
        {"first": 8, "words": D3_PRISON_DOORS},
        {"first": 38, "words": D3_PRISON_LOWER},
        {"first": 53, "words": D3_PRISON_WALLS},
        {"first": 83, "words": D3_PRISON_CEIL},
    ]
    sewer_splices = [
        {"first": 0, "words": D3_SEWER_DOORS},
        {"first": 8, "words": D3_SEWER_DOORS},
        {"first": 38, "words": D3_SEWER_LOWER},
        {"first": 53, "words": D3_SEWER_WALLS},
        {"first": 83, "words": D3_SEWER_CEIL},
    ]
    sewer072_splices = [
        {"first": 0, "words": D3_SEWER072_DOORS},
        {"first": 8, "words": D3_SEWER072_DOORS},
        {"first": 53, "words": D3_SEWER072_WALLS},
        {"first": 88, "words": ["$1085", "$1085"]},
    ]
    d_dfr_meta = {
        "pattern_lookup": "Oracle_D3DungeonDoor_PatternLookup",
        "stair_up_n": "Oracle_D3DungeonArt_StairUp_N",
        "stair_down_n": "Oracle_D3DungeonArt_StairDown_N",
        "json": "Dungeons/Data/mc_kits/d3_kalyxo_dungeon/d3_dungeon_door_frames.json",
    }
    p4f_dfr_meta = {
        "pattern_lookup": "Oracle_D3Prison4FDoor_PatternLookup",
        "json": "Dungeons/Data/mc_kits/d3_kalyxo_prison4f/d3_prison4f_door_frames.json",
    }

    # ------------------------------------------------------------------
    # 3. S1 SHRINE OF WISDOM ($9A) — Bank $72 (Slots 1=$01, 3=$62, 5=$26, 6=$1B; avoids SkyMainGroup08 Slot 0/2!)
    # ------------------------------------------------------------------
    s1_slots = {1: 0x01, 3: 0x62, 5: 0x26, 6: 0x1B}
    s1_doors_protected = gwp.door_chars(rom)
    s1_floors = gwp.floor_chars(rom, list(S1_ROOMS))
    fancy_exit_chars = _fancy_exit_chars(rom)
    s1_pools = {
        sl: [
            c for c in range(sl * 0x40, (sl + 1) * 0x40)
            if c not in S1_NONWALL[sl]
            and c not in s1_floors
            and c not in fancy_exit_chars
            and (sl != 6 or c not in s1_doors_protected)
            and c not in set(range(0x1B0, 0x1D0))
        ]
        for sl in (1, 3, 5, 6)
    }
    s1_alloc = StrictAllocator("s1_shrine_wisdom", rom, s1_slots, s1_pools)
    s1_wn = w1._crop_md01(md01, 256, 0, 2, 4, w1.MD01_WALL_RGB, clean_moss=False)
    s1_ws = w1._crop_md01(md01, 256, 32, 2, 4, w1.MD01_WALL_RGB, clean_moss=False)
    s1_ww = w1._crop_md01(md01, 224, 0, 4, 2, w1.MD01_WALL_RGB, clean_moss=False)
    s1_we = w1._crop_md01(md01, 192, 0, 4, 2, w1.MD01_WALL_RGB, clean_moss=False)
    # Walls/corners/diags strictly in high-half Slots 1 & 3; Pal-2 DFR1 doors (Pal 2 LO == HI) prefer Slot 6 then 3/1/5
    s1_words = _build_walls_for_kit(
        s1_alloc, s1_wn, s1_ws, s1_ww, s1_we, (1, 3), floor_pal_idx=3,
        trim_tile=mck.load_rom_sheet_3bpp(rom, s1_slots[5])[0x33],
    )
    # S1/S2 south exits (0CA, 083, 084) keep master's native ornate fancy exit (obj2656):
    # no Grandexit_S stamp, and the pools above leave its chars untouched.
    shrine_skip = {"Sealed_N", "Sealed_S", "Blasted_N", "Blasted_S"}
    s1_skip = shrine_skip | {"Sealed_W", "Sealed_E", "Blasted_W", "Blasted_E"}
    s1_doors_raw = {k: v for k, v in _make_md01_door_dict(s1_wn, s1_ws, s1_ww, s1_we, False).items() if k not in s1_skip}
    s1_stamps_json, s1_stamps_asm = _encode_stamps(s1_alloc, "S1WisdomArt", s1_doors_raw, (5, 3, 1, 6), (1, 3))
    s1_splices = [
        {"first": 0, "words": S1_DOORS},
        {"first": 8, "words": S1_DOORS},
        {"first": 38, "words": S1_LOWER},
        {"first": 53, "words": S1_WALLS},
        {"first": 83, "words": S1_CEIL},
    ]
    s1_dfr_meta = {
        "pattern_lookup": "Oracle_S1WisdomDoor_PatternLookup",
        "grand_exit_s": None,
        "stair_up_n": "Oracle_S1WisdomArt_StairUp_N",
        "stair_down_n": "Oracle_S1WisdomArt_StairDown_N",
        "json": "Dungeons/Data/mc_kits/s1_shrine_wisdom/s1_wisdom_door_frames.json",
    }

    # ------------------------------------------------------------------
    # 4. S2 SHRINE OF POWER ($8B) — Bank $72 (Slots 1=$03, 2=$12, 3=$0B, 5=$29)
    # ------------------------------------------------------------------
    s2_slots = {1: 0x03, 2: 0x12, 3: 0x0B, 5: 0x29}
    s2_floors = gwp.floor_chars(rom, list(S2_ROOMS))
    s2_pools = {
        sl: [
            c for c in range(sl * 0x40, (sl + 1) * 0x40)
            if c not in S2_NONWALL[sl]
            and c not in s2_floors
            and c not in fancy_exit_chars
            and c not in set(range(0x1B0, 0x1D0))
        ]
        for sl in (1, 2, 3, 5)
    }
    s2_alloc = StrictAllocator("shrine_power_lava", rom, s2_slots, s2_pools)
    template = StrictAllocator("s2_wall_collision", rom, s2_slots, s2_pools)
    template_words = _build_walls_for_kit(template, md_wn, md_ws, md_ww, md_we, (1, 3, 2), floor_pal_idx=3)
    s2_words = _restore_caldera_walls(s2_alloc, template, template_words)
    s2_skip = shrine_skip | {"Sealed_W", "Sealed_E", "Blasted_W", "Blasted_E"}
    s2_doors_raw = {k: v for k, v in _make_md01_door_dict(md_wn, md_ws, md_ww, md_we, True).items() if k not in s2_skip}
    s2_stamps_json, s2_stamps_asm = _encode_stamps(s2_alloc, "S2PowerArt", _caldera_doors(s2_doors_raw), (5, 3, 1), (1, 3))
    # The volcanic caverns use the native south cave mouth.
    s2_splices = [
        {"first": 0, "words": S2_DOORS},
        {"first": 8, "words": S2_DOORS},
        {"first": 23, "words": S2_BASALT},
        {"first": 38, "words": S2_LOWER},
        {"first": 53, "words": S2_WALLS},
        {"first": 75, "words": S2_LAVA},
        {"first": 85, "words": ["$044A"]},
        {"first": 87, "words": ["$1053"]},
        {"first": 88, "words": ["$0C44", "$0C44"]},
    ]
    s2_dfr_meta = {
        "pattern_lookup": "Oracle_S2PowerDoor_PatternLookup",
        "grand_exit_s": None,
        "stair_up_n": "Oracle_S2PowerArt_StairUp_N",
        "stair_down_n": "Oracle_S2PowerArt_StairDown_N",
        "json": "Dungeons/Data/mc_kits/s2_shrine_power/s2_power_door_frames.json",
    }

    # Summarize allocations before optional write
    for name, al in (
        ("d3_kalyxo_main", castle_alloc),
        ("d3_kalyxo_prison", prison_alloc),
        ("d3_kalyxo_sewer", sewer_alloc),
        ("s1_shrine_wisdom", s1_alloc),
        ("shrine_power_lava", s2_alloc),
    ):
        comp_sz = sum(len(lz2.compress_optimal(mck.tiles_to_3bpp_bytes(t))) for t in al.sheets.values())
        print(
            f"[{name}] alloc={len(al.allocated_chars)} "
            f"rem={ {s: len(p) for s, p in al.slot_pools.items()} } est_lz2={comp_sz} B"
        )
        results[name] = {"alloc": al, "est_lz2": comp_sz}

    if write:
        # Check D3 Castle DFR1 + D3 Dungeon DFR1 fit inside $71B600..$71BFFF (2,560 B)
        # Closed key stairs ($27BE/$27D6) draw the key door: vanilla obj27BE == obj278E.
        shutter_ns_extra = {"2836": "Shutter_N", "2AF8": "Shutter_S"}
        c_native = {
            **d6b.D6_DFR1_NATIVE_OFFSETS,
            **shutter_ns_extra,
            # no Key_N stamp: key stairs fall back to vanilla like $278E
            "2958": "Passage_N",
            "2866": "Passage_N", "2B28": "Passage_S", "2D72": "Passage_W", "2F72": "Passage_E",
            "28AE": "Passage_N", "2B70": "Passage_S", "2DBA": "Passage_W", "2FBA": "Passage_E",
        }
        d_native = {
            **d6b.D6_DFR1_NATIVE_OFFSETS,
            **shutter_ns_extra,
            "27BE": "Key_N", "27D6": "Key_N",
            "2CFA": "Sealed_W", "2EFA": "Sealed_E",  # 0x28 DashWall in 081<->082
        }
        s1_native = {**d6b.D6_DFR1_NATIVE_OFFSETS, **shutter_ns_extra, "27BE": "Key_N", "27D6": "Key_N"}
        s2_native = {**d6b.D6_DFR1_NATIVE_OFFSETS, **shutter_ns_extra, "27BE": "Key_N", "27D6": "Key_N"}

        # D3 DFR1: Castle in $71B600..$71BBDF (~1,470 B), Prison/Sewer in $71BBE0..$71BFFF? Wait: measure exact sizes!
        c_dfr_bytes = _write_dfr1_pair(
            "d3_kalyxo_castle", "d3_castle_door_frames.json", "d3_castle_door_patterns.asm",
            "d3_kalyxo_castle", ["92", "93", "8A"],
            0x71B600, 0x71C000, 0x71, "D3CastleArt", "D3CastleDoor_PatternLookup",
            c_stamps_json, c_stamps_asm, c_native, grand_exit_label="Grandexit_S",
        )
        d_org = 0x71B600 + c_dfr_bytes
        if d_org >= 0x71C000:
            raise RuntimeError(f"Castle DFR1 exceeded $71C000: ${d_org:06X}")
        d_dfr_bytes = _write_dfr1_pair(
            "d3_kalyxo_dungeon", "d3_dungeon_door_frames.json", "d3_dungeon_door_patterns.asm",
            "d3_kalyxo_dungeon", ["94", "95", "96"],
            d_org, 0x71C000, 0x71, "D3DungeonArt", "D3DungeonDoor_PatternLookup",
            p_stamps_json, p_stamps_asm, d_native, grand_exit_label=None,
        )
        p4f_org = d_org + d_dfr_bytes
        p4f_native = {k: v for k, v in d6b.D6_DFR1_NATIVE_OFFSETS.items() if v in p4f_doors_raw}
        p4f_dfr_bytes = _write_dfr1_pair(
            "d3_kalyxo_prison4f", "d3_prison4f_door_frames.json", "d3_prison4f_door_patterns.asm",
            "d3_kalyxo_prison4f", ["91"],
            p4f_org, 0x71C000, 0x71, "D3Prison4FArt", "D3Prison4FDoor_PatternLookup",
            p4f_stamps_json, p4f_stamps_asm, p4f_native, grand_exit_label=None,
        )
        print(
            f"D3 DFR1: Castle={c_dfr_bytes} B + Dungeon={d_dfr_bytes} B + P4F={p4f_dfr_bytes} B "
            f"= {c_dfr_bytes + d_dfr_bytes + p4f_dfr_bytes} B (end=${p4f_org + p4f_dfr_bytes:06X} <= $71C000)"
        )

        s1_dfr_bytes = _write_dfr1_pair(
            "s1_shrine_wisdom", "s1_wisdom_door_frames.json", "s1_wisdom_door_patterns.asm",
            "s1_shrine_wisdom", ["9A"],
            0x72E600, 0x72F000, 0x72, "S1WisdomArt", "S1WisdomDoor_PatternLookup",
            s1_stamps_json, s1_stamps_asm, s1_native, grand_exit_label=None,
        )
        s2_org = 0x72E600 + s1_dfr_bytes
        s2_dfr_bytes = _write_dfr1_pair(
            "s2_shrine_power", "s2_power_door_frames.json", "s2_power_door_patterns.asm",
            "shrine_power_lava", ["8B"],
            s2_org, 0x72F000, 0x72, "S2PowerArt", "S2PowerDoor_PatternLookup",
            s2_stamps_json, s2_stamps_asm, s2_native, grand_exit_label=None,
        )
        print(f"S1+S2 DFR1: S1={s1_dfr_bytes} B + S2={s2_dfr_bytes} B = {s1_dfr_bytes + s2_dfr_bytes} B (end=${s2_org + s2_dfr_bytes:06X} <= $72F000)")

        # Throne $059 shares the Castle slot 0/1/2 door tiles, but its own row 2 is the
        # native cyan/white door row (kept for the native fancy exit). Its frames use the
        # same Castle tiles on Pal 5 = the room's own D3_CASTLE_WALLS row; the south fancy
        # exit stays native (no Grandexit_S).
        t_org = s2_org + s2_dfr_bytes
        t_families = (
            "Passage_N", "Passage_S", "Passage_W", "Passage_E",
            "Key_W", "Key_E", "Shutter_W", "Shutter_E", "StairUp_N", "StairDown_N",
        )

        def _pal5(word: str) -> str:
            v = int(word, 16)
            return word if v == 0xFFFF else f"{(v & ~0x1C00) | (5 << 10):04X}"

        t_stamps_json = {
            f"D3ThroneArt_{fam}": {**c_stamps_json[f"D3CastleArt_{fam}"],
                                    "words": [_pal5(w) for w in c_stamps_json[f"D3CastleArt_{fam}"]["words"]]}
            for fam in t_families
        }
        t_stamps_asm = {k: v["words"] for k, v in t_stamps_json.items()}
        t_native = {k: v for k, v in c_native.items() if v in t_families}
        t_dfr_bytes = _write_dfr1_pair(
            "d3_kalyxo_throne_059", "d3_throne_door_frames.json", "d3_throne_door_patterns.asm",
            "d3_kalyxo_throne_059", ["8A"],
            t_org, 0x72F000, 0x72, "D3ThroneArt", "D3ThroneDoor_PatternLookup",
            t_stamps_json, t_stamps_asm, t_native, grand_exit_label=None,
        )
        print(f"Throne DFR1: {t_dfr_bytes} B (end=${t_org + t_dfr_bytes:06X} <= $72F000)")
        if t_org + t_dfr_bytes > 0x72F000:
            raise RuntimeError(f"Throne DFR1 exceeded $72F000: ${t_org + t_dfr_bytes:06X}")

        # Emit D3 kits ($92, $93, $8A, $94, $91, $95, $96) + S1 ($9A) + S2 ($8B)
        b71 = 0
        b71 += _write_kit_files(
            "d3_kalyxo_main", "d3_kalyxo_main", "D3M",
            "D3 Kalyxo Castle Main — MC Pearl-Lavender Marble 4-Tile Walls, Crimson Doors & Grand Exit",
            D3_MAIN_ROOMS, 0x02, 0x00, 0x0000, 0x92, 0x71, 0,
            castle_alloc, castle_slots, None,
            sorted(castle_alloc.allocated_chars), castle_alloc.tile_types,
            castle_splices, c_words, c_dfr_meta, rom,
        )
        _write_kit_files(
            "d3_kalyxo_castle", "d3_kalyxo_castle", "D3C",
            "D3 Kalyxo Castle Entrance/Halls (bs=$00) — shares Main MC marble & crimson door streams",
            D3_HC_ROOMS, 0x00, 0x00, 0x0000, 0x93, 0x71, 0,
            None, None, [
                {"remap_from": "0x00", "symbol": "WallSel_KitRemap_d3_kalyxo_main_slot0"},
                {"remap_from": "0x01", "symbol": "WallSel_KitRemap_d3_kalyxo_main_slot1"},
                {"remap_from": "0x10", "symbol": "WallSel_KitRemap_d3_kalyxo_main_slot2"},
            ],
            sorted(castle_alloc.allocated_chars), castle_alloc.tile_types,
            castle_splices, c_words, c_dfr_meta, rom,
        )
        # Upgrade Throne 059: keep exact Slot 3/5/6 crest/arches at $64A000..$64ACC4, add Slot 0/1/2 Castle walls/DFR1!
        throne_kit = json.loads((KITS_DIR / "d3_kalyxo_throne_059.kit.json").read_text(encoding="utf-8"))
        throne_kit["private_row"] = None
        throne_kit["stream_bank"] = "0x64"
        throne_kit["palette"] = None
        throne_kit["sync_streams"] = [
            {"remap_from": "0x00", "symbol": "WallSel_KitRemap_d3_kalyxo_main_slot0"},
            {"remap_from": "0x01", "symbol": "WallSel_KitRemap_d3_kalyxo_main_slot1"},
            {"remap_from": "0x10", "symbol": "WallSel_KitRemap_d3_kalyxo_main_slot2"},
        ]
        t_ip = sorted({int(c, 16) for c in throne_kit.get("in_place", [])} | castle_alloc.allocated_chars)
        t_tt = {**throne_kit.get("tile_types", {}), **{f"{c:03X}": f"0x{t:02X}" for c, t in castle_alloc.tile_types.items()}}
        throne_kit["in_place"] = [f"{c:03X}" for c in t_ip]
        throne_kit["tile_types"] = dict(sorted(t_tt.items()))
        throne_kit["expanded_palette"] = {"copy_of": "0x00", "copy_offset": "0x0000", "splices": throne_splices}
        throne_kit["classes"] = sorted(c_words.keys())
        throne_kit["door_frames"] = {
            "pattern_lookup": "Oracle_D3ThroneDoor_PatternLookup",
            "grand_exit_s": None,
            "stair_up_n": "Oracle_D3ThroneArt_StairUp_N",
            "stair_down_n": "Oracle_D3ThroneArt_StairDown_N",
            "json": "Dungeons/Data/mc_kits/d3_kalyxo_throne_059/d3_throne_door_frames.json",
        }
        throne_kit["note"] = (
            "Room $059 Royal Throne Hall: preserves $64A000..$64ACC4 Slot 3/5/6 crest & paired arches + "
            "adds 4-tile MC marble walls via Castle Slot 0/1/2 sync_streams; DFR1 frames reuse the Castle "
            "door tiles on the room's Pal 5 wall row, and the south exit stays the native fancy exit."
        )
        (KITS_DIR / "d3_kalyxo_throne_059.kit.json").write_text(json.dumps(throne_kit, indent=1) + "\n", encoding="utf-8")
        rom_sha = hashlib.sha256(rom).hexdigest()
        (WALL_PROFILES_DIR / "d3_kalyxo_throne_059.words.json").write_text(json.dumps({
            "profile": "d3_kalyxo_throne_059",
            "source_rom_sha256": rom_sha, "base_rom_sha256": rom_sha, "reference_rom_sha256": None,
            "note": throne_kit["note"], "classes": c_words,
        }, indent=1) + "\n", encoding="utf-8")

        b71 += _write_kit_files(
            "d3_kalyxo_prison", "d3_kalyxo_prison", "D3P",
            "D3 Kalyxo Prison (bs=$01) — MC Dark Pewter Stone 4-Tile Walls & Iron Doors",
            D3_PRISON_01_ROOMS, 0x01, 0x02, 0x00B4, 0x94, 0x71, 0,
            prison_alloc, {0: 0x0A, 1: 0x01, 3: 0x08}, [
                {"remap_from": "0x00", "symbol": "WallSel_KitRemap_d3_kalyxo_prison_slot0"},
            ],
            sorted(prison_alloc.allocated_chars), prison_alloc.tile_types,
            prison_splices, p_words_full, d_dfr_meta, rom,
        )
        _write_kit_files(
            "d3_kalyxo_prison_4f", "d3_kalyxo_prison_4f", "D3P4",
            "D3 Kalyxo Prison 4F ($064/$065, effective Prison bs=$01 template for bs=$4F Slots 0=$00/$0A/$40 & 3=$08)",
            D3_PRISON_4F_ROOMS, 0x01, 0x02, 0x00B4, 0x91, 0x71, 0,
            None, None, [
                {"remap_from": "0x00", "symbol": "WallSel_KitRemap_d3_kalyxo_prison_slot0"},
                {"remap_from": "0x0A", "symbol": "WallSel_KitRemap_d3_kalyxo_prison_slot0"},
                {"remap_from": "0x40", "symbol": "WallSel_KitRemap_d3_kalyxo_prison_slot0"},
                {"remap_from": "0x08", "symbol": "WallSel_KitRemap_d3_kalyxo_prison_slot3"},
                {"remap_from": "0x21", "symbol": "WallSel_KitRemap_d3_kalyxo_prison_slot3"},
            ],
            [c for c in sorted(prison_alloc.allocated_chars) if (c >> 6) in (0, 3)],
            {c: t for c, t in prison_alloc.tile_types.items() if (c >> 6) in (0, 3)},
            prison_splices, p4f_classes, p4f_dfr_meta, rom,
        )
        b71 += _write_kit_files(
            "d3_kalyxo_sewer", "d3_kalyxo_sewer", "D3S",
            "D3 Kalyxo Sewer ($071/$081/$082) — MC Moss-Slate 4-Tile Walls & Iron/Cracked Doors",
            D3_SEWER_12_ROOMS, 0x03, 0x12, 0x0654, 0x95, 0x71, 0,
            sewer_alloc, {3: 0x07}, [
                {"remap_from": "0x01", "symbol": "WallSel_KitRemap_d3_kalyxo_prison_slot1"},
            ],
            sorted(sewer_alloc.allocated_chars), sewer_alloc.tile_types,
            sewer_splices, sw_words_full, d_dfr_meta, rom,
        )
        _write_kit_files(
            "d3_kalyxo_sewer_072", "d3_kalyxo_sewer_072", "D3G",
            "D3 Kalyxo Garrison Barracks ($072 pal=$04) — shares Sewer 4-Tile Stone & Bronze Doors",
            D3_SEWER_04_ROOMS, 0x03, 0x04, 0x0168, 0x96, 0x71, 0,
            None, None, [
                {"remap_from": "0x01", "symbol": "WallSel_KitRemap_d3_kalyxo_prison_slot1"},
                {"remap_from": "0x07", "symbol": "WallSel_KitRemap_d3_kalyxo_sewer_slot3"},
            ],
            sorted(sewer_alloc.allocated_chars), sewer_alloc.tile_types,
            sewer072_splices, sw_words_full, d_dfr_meta, rom,
        )
        print(f"Bank $71 slice 0 total .lz2 = {b71} B / 7680 B limit")
        if b71 > 7680:
            raise RuntimeError(f"Bank $71 slice 0 overflow: {b71} B > 7680 B")

        b72 = 0
        b72 += _write_kit_files(
            "s1_shrine_wisdom", "s1_shrine_wisdom", "S1W",
            "S1 Shrine of Wisdom — MC Deepwood Emerald-Slate 4-Tile Temple Walls & Doors",
            S1_ROOMS, 0x08, 0x12, 0x0654, 0x9A, 0x72, None,
            s1_alloc, s1_slots, None,
            sorted(s1_alloc.allocated_chars), s1_alloc.tile_types,
            s1_splices, s1_words, s1_dfr_meta, rom,
        )
        lava_rel = "Data/graphics/editable/mc_kits/shrine_power_earth_boulders/shrine_power_lava_anim.lz2"
        # A slot with no S2 allocation is the unchanged base sheet: ship no private copy
        # (Slot 2 $12 once the native fancy exit chars $088/$089 are reserved).
        s2_written = {sl: sid for sl, sid in s2_slots.items() if any(c >> 6 == sl for c in s2_alloc.allocated_chars)}
        b72 += _write_kit_files(
            "shrine_power_lava", "shrine_power_lava", "SPL1",
            "S2 Shrine of Power — MinishCave2 Volcanic Boulders, Rounded Cavern Doors & Molten $5D Lava",
            S2_ROOMS, 0x0D, 0x18, 0x0870, 0x8B, 0x72, None,
            s2_alloc, s2_written, [{"remap_from": "0x5D", "stream_file": lava_rel}],
            sorted(s2_alloc.allocated_chars), s2_alloc.tile_types,
            s2_splices, s2_words, s2_dfr_meta, rom,
        )
        b72 += (REPO / lava_rel).stat().st_size
        b72_gwp = sum(
            len(lz2.compress(mck.tiles_to_3bpp_bytes(tiles)))
            for al, written in ((s1_alloc, s1_slots), (s2_alloc, s2_written))
            for sl, tiles in al.sheets.items() if sl in written
        ) + (REPO / lava_rel).stat().st_size
        print(f"Bank $72 total .lz2 (S1 + S2 + lava) = {b72} B opt / {b72_gwp} B gwp / 9728 B limit")
        if b72 > 9728 or b72_gwp > 9728:
            raise RuntimeError(f"Bank $72 overflow: {b72} B opt / {b72_gwp} B gwp > 9728 B")

        # Update wall_profiles.json cleanly (preserving all existing non-Wave2B entries)
        cfg = json.loads(WALL_PROFILES_JSON.read_text(encoding="utf-8"))
        by_id = {p["id"]: p for p in cfg["profiles"]}
        by_name = {g["name"]: g for g in cfg["groups"]}
        next_id = max(by_id) + 1

        def upsert_prof(pid: int | None, name: str, kit: str, note: str) -> None:
            nonlocal next_id
            use_id = pid if pid is not None else next(
                (p["id"] for p in cfg["profiles"] if p["name"] == name), None
            )
            if use_id is None:
                use_id = next_id
                next_id += 1
            entry = {"id": use_id, "name": name, "words": f"{kit}.words.json", "kit": kit, "note": note}
            if use_id in by_id:
                by_id[use_id].clear()
                by_id[use_id].update(entry)
            else:
                cfg["profiles"].append(entry)
                by_id[use_id] = entry

        def upsert_grp(name: str, prof: str, rooms: tuple[int, ...]) -> None:
            entry = {"name": name, "profile": prof, "rooms": [f"{r:03X}" for r in rooms]}
            if name in by_name:
                by_name[name].clear()
                by_name[name].update(entry)
            else:
                cfg["groups"].append(entry)
                by_name[name] = entry

        upsert_prof(12, "d3_kalyxo_castle", "d3_kalyxo_castle", "D3 Kalyxo Castle Entrance/Halls (bs=$00)")
        upsert_prof(16, "d3_kalyxo_throne_059", "d3_kalyxo_throne_059", "D3 Royal Throne Hall $059 (Crest + MC 4-tile)")
        upsert_prof(17, "shrine_power_lava", "shrine_power_lava", "S2 Shrine of Power Redrock 4-Tile + Molten Lava")
        upsert_prof(None, "d3_kalyxo_main", "d3_kalyxo_main", "D3 Kalyxo Castle Main Wing (bs=$02)")
        upsert_prof(None, "d3_kalyxo_prison", "d3_kalyxo_prison", "D3 Kalyxo Prison Wing (bs=$01)")
        upsert_prof(None, "d3_kalyxo_prison_4f", "d3_kalyxo_prison_4f", "D3 Kalyxo Prison 4F ($064/$065 bs=$4F)")
        upsert_prof(None, "d3_kalyxo_sewer", "d3_kalyxo_sewer", "D3 Kalyxo Sewer Basement (pal=$12)")
        upsert_prof(None, "d3_kalyxo_sewer_072", "d3_kalyxo_sewer_072", "D3 Kalyxo Garrison Barracks ($072 pal=$04)")
        upsert_prof(None, "s1_shrine_wisdom", "s1_shrine_wisdom", "S1 Shrine of Wisdom (bs=$08 pal=$12)")

        # Rename hyrule_castle group -> d3_kalyxo_castle and update rooms
        cfg["groups"] = [g for g in cfg["groups"] if g["name"] != "hyrule_castle"]
        by_name = {g["name"]: g for g in cfg["groups"]}
        upsert_grp("d3_kalyxo_castle", "d3_kalyxo_castle", D3_HC_ROOMS)
        upsert_grp("d3_kalyxo_main", "d3_kalyxo_main", D3_MAIN_ROOMS)
        upsert_grp("d3_kalyxo_throne_059", "d3_kalyxo_throne_059", D3_THRONE_ROOMS)
        upsert_grp("d3_kalyxo_prison", "d3_kalyxo_prison", D3_PRISON_01_ROOMS)
        upsert_grp("d3_kalyxo_prison_4f", "d3_kalyxo_prison_4f", D3_PRISON_4F_ROOMS)
        upsert_grp("d3_kalyxo_sewer", "d3_kalyxo_sewer", D3_SEWER_12_ROOMS)
        upsert_grp("d3_kalyxo_sewer_072", "d3_kalyxo_sewer_072", D3_SEWER_04_ROOMS)
        upsert_grp("s1_shrine_wisdom", "s1_shrine_wisdom", S1_ROOMS)
        upsert_grp("shrine_power", "shrine_power_lava", S2_ROOMS)
        cfg["profiles"].sort(key=lambda p: p["id"])
        WALL_PROFILES_JSON.write_text(json.dumps(cfg, indent=1) + "\n", encoding="utf-8")

        # Export Yaze editable 4BPP assets & register in yaze_editable_manifest.json
        manifest = ysync.load_manifest(MANIFEST_PATH)
        _export_editable_asset(
            manifest, "d3_kalyxo_castle", "D3 Kalyxo Castle — MC Pearl Marble Walls & Crimson Doors",
            castle_alloc.sheets, [0, 1, 2], D3_CASTLE_WALLS, D3_CASTLE_DOORS, D3_CASTLE_LOWER, 0x71,
        )
        _export_editable_asset(
            manifest, "d3_kalyxo_prison", "D3 Kalyxo Prison — MC Pewter Stone Walls & Iron Doors",
            prison_alloc.sheets, [0, 1, 3], D3_PRISON_WALLS, D3_PRISON_DOORS, D3_PRISON_LOWER, 0x71,
        )
        _export_editable_asset(
            manifest, "d3_kalyxo_sewer", "D3 Kalyxo Sewer — MC Moss-Slate Walls & Doors",
            sewer_alloc.sheets, [1, 3], D3_SEWER_WALLS, D3_SEWER_DOORS, D3_SEWER_LOWER, 0x71,
        )
        _export_editable_asset(
            manifest, "s1_shrine_wisdom", "S1 Shrine of Wisdom — MC Deepwood Emerald Walls & Doors",
            s1_alloc.sheets, [1, 3, 5, 6], S1_WALLS, S1_DOORS, S1_LOWER, 0x72,
        )
        _export_editable_asset(
            manifest, "s2_shrine_power", "S2 Shrine of Power — Volcanic Boulders & Rounded Cavern Doors",
            s2_alloc.sheets, sorted(s2_written), S2_WALLS, S2_DOORS, S2_LOWER, 0x72,
        )
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print("Updated Wave 2B kits, DFR1 patterns, wall_profiles.json, and yaze_editable_manifest.json")

    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", type=Path, default=DEFAULT_BASE_ROM)
    ap.add_argument("--build", action="store_true")
    args = ap.parse_args()
    build_all(args.rom.read_bytes(), write=args.build)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
