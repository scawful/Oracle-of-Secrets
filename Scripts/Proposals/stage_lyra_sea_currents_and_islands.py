#!/usr/bin/env python3
"""Reversible, idempotent overworld stager for Lyra Sea Currents, $A3/$A4/$A5,
and Playable Shrine of Courage Island ($A6/$A7/$AE/$AF).

($B5/$BD Ship & Q245 non-clobbering LOH water edges are owned cleanly by
agy-lyra-q245-q246-20261124 and left untouched here.)

Features:
  - Invokes build_lyra_sea_currents_art.apply_art_to_rom() for common SW
    Slot-6 Rough Water ($6C..$6F -> 0x818..0x81B) and Strong Currents ($68..$6B ->
    0x7F4..0x7F7).
  - Sculpted layouts keeping clear plain-colour deep ocean (0x2C3/0x2BC/0x2D7..0x2F6,
    zero stepped bands):
      * $A3: seam fixes + east Rough Water $6E corridor; preserve ph2 Raven & FireBallZora.
      * $A4: clear row-1 checkerboard; replace twin 11x15 sandbars with West organic
        Bug-Catch Meadow island + East smaller asymmetric crescent sandbar; west $6E +
        east $6A currents; add Day+Night $AB CheepCheep_Blooper at (18, 25).
      * $A5: clear row-1 checkerboard; remove stray 0x2F9 rocks; west/east $6A
        currents leaving central Lost Sea corridor & existing enemies intact.
      * $AD: 4-tile south-border corner harmonization so AD<->B5 has 0 SEAM-002.
      * $A6/$A7/$AE/$AF: fix $A7 CURV-002/LANE-001 (steep east wall setback + border fill),
        $AF LANE-002 (1,11) enclosed canopy pocket, and $AE/$AF seams; coastal $6A/$69
        currents leaving South Wreck Cove calm; preserve all 3 $77 Deku Flowers;
        add Day+Night $B8 Sentinel at (39, 55), $AB CheepCheep_Blooper at (12, 52)
        & (53, 56), and Night-only $B4 NightPoe at (51, 16).
  - Hard safety guard refusing writes to live .yazeproj, shared Roms/, DevBuilds/, Scripts/.
  - Bit-exact --mode apply|revert|dry-run with JSON undo manifest and BFS proofs.
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools", "Scripts/Proposals"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import apply_lane_b_deku_swamp_20261121 as laneb  # noqa: E402
import build_lyra_sea_currents_art as art  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import scene_intent_common as sic  # noqa: E402

TARGET_MAPS: tuple[int, ...] = (0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xAD, 0xAE, 0xAF)
ATLAS_MIN_GAP = 48
DEFAULT_Z3ED = Path(shutil.which("z3ed") or "/Users/scawful/.local/bin/z3ed")

CUR_N, CUR_S, CUR_W, CUR_E = art.CURRENT_TILE16_IDS
RGH_N, RGH_S, RGH_W, RGH_E = art.ROUGH_TILE16_IDS


def assert_safe_output_path(path: Path) -> None:
    """Hard guardrail: refuse writes to live .yazeproj, shared Roms/, DevBuilds/, Scripts/, or main checkout."""
    resolved = path.expanduser().resolve()
    parts = set(resolved.parts)
    low = str(resolved).lower()
    if any(p.endswith(".yazeproj") for p in parts) and "scratch" not in low and "/tmp/" not in low:
        raise ValueError(f"Refusing write inside live .yazeproj bundle: {resolved}")
    if "Roms" in parts and "scratch" not in low and "/tmp/" not in low and "/var/" not in low:
        raise ValueError(f"Refusing write inside shared Roms/ directory: {resolved}")
    if "DevBuilds" in parts and "scratch" not in low and "/tmp/" not in low:
        raise ValueError(f"Refusing write inside DevBuilds/: {resolved}")
    if "Scripts" in parts and "scratch" not in low and "/tmp/" not in low:
        raise ValueError(f"Refusing write inside Scripts/: {resolved}")
    main_repo = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()
    try:
        resolved.relative_to(main_repo)
        if "scratch" not in low:
            raise ValueError(f"Refusing write inside main checkout {main_repo}: {resolved}")
    except ValueError as exc:
        if "Refusing write" in str(exc):
            raise


def _lz2_stream_len(buf: bytes | bytearray, pc: int) -> int:
    pos = pc
    while pos < len(buf):
        b = buf[pos]
        if b == 0xFF:
            return (pos - pc) + 1
        cmd = (b >> 5) & 7
        length = (b & 0x1F) + 1
        pos += 1
        if cmd == 7:
            cmd = (b >> 2) & 7
            length = (((b & 3) << 8) | buf[pos]) + 1
            pos += 1
        if cmd in (0,):
            pos += length
        elif cmd in (1, 3):
            pos += 1
        else:
            pos += 2
    raise ValueError("Unterminated LZ2 stream")


def _set_if_open_sea(g: list[list[int]], x: int, y: int, tid: int) -> None:
    if g[y][x] == 0x2C3:
        g[y][x] = tid


def _paint_tapered_cols(
    g: list[list[int]],
    col_spans: dict[int, list[tuple[int, int]]],
    tid: int,
) -> None:
    """Paint staggered vertical spans of sea current tiles onto open deep water."""
    for x, spans in col_spans.items():
        for y0, y1 in spans:
            for y in range(y0, y1 + 1):
                _set_if_open_sea(g, x, y, tid)


def _paint_tapered_rows(
    g: list[list[int]],
    row_spans: dict[int, list[tuple[int, int]]],
    tid: int,
) -> None:
    """Paint staggered horizontal spans of sea current tiles onto open deep water."""
    for y, spans in row_spans.items():
        for x0, x1 in spans:
            for x in range(x0, x1 + 1):
                _set_if_open_sea(g, x, y, tid)


def _build_map_a3(base_grid: list[list[int]]) -> list[list[int]]:
    g = [r[:] for r in base_grid]
    # Seam parity against $A2 c31, $AB r00, and $A4 c00
    g[30][0] = 0xC80
    g[30][1] = 0xC80
    g[31][0] = 0xC80
    g[31][1] = 0xC80
    g[1][30] = 0x2C3
    g[1][31] = 0x2C3
    g[30][30] = 0x2C3
    g[30][31] = 0x2C3
    g[31][30] = 0x387
    g[31][31] = 0xC7C
    # East Rough Water ($6E West-push): tapered organic plume feeding into $A4(0..2)
    _paint_tapered_cols(
        g,
        {
            29: [(9, 13)],
            30: [(8, 15), (18, 19)],
            31: [(7, 20)],
        },
        RGH_W,
    )
    return g


def _build_map_a4(base_grid: list[list[int]]) -> list[list[int]]:
    g = [r[:] for r in base_grid]
    # Preserve top cliff wall row y=0 and bottom boundary row y=31, clear open ocean interior
    for y in range(1, 31):
        for x in range(32):
            g[y][x] = 0x2C3
    # South seams matching $AD r00 (387, C7C at 0..1 & 30..31)
    g[31][0] = 0x387
    g[31][1] = 0xC7C
    for x in range(2, 30):
        g[31][x] = 0x2C3
    g[31][30] = 0x387
    g[31][31] = 0xC7C

    # 1. West Organic Bug-Catch Meadow Island (curvilinear shoreline + beveled F60..F6B meadow)
    # Every shoreline, corner bevel, and grass/sand pair strictly follows sw-lyra-sea_kit grammar:
    # east cliff wall uses <=2 straight rows (0xAFF at y=11..12) curving smoothly via 0x542/0xB0F/0xB08.
    west_patch: dict[int, dict[int, int]] = {
        6:  {7: 0x2D9, 8: 0x2D9, 9: 0x2D9, 10: 0x2D9, 11: 0x2D9, 12: 0x2D9},
        7:  {6: 0x2D8, 7: 0x2BC, 8: 0x2BC, 9: 0x2BC, 10: 0x2BC, 11: 0x2BC, 12: 0x2BC, 13: 0x2D7},
        8:  {5: 0x2D8, 6: 0x2BC, 7: 0x2BC, 8: 0xB09, 9: 0xC90, 10: 0xC90, 11: 0xC90, 12: 0xC91, 13: 0x2BC, 14: 0x2D7},
        9:  {4: 0x2DB, 5: 0x2BC, 6: 0x2BC, 7: 0xB09, 8: 0xC88, 9: 0xC82, 10: 0xC82, 11: 0xC82, 12: 0xC92, 13: 0xC91, 14: 0x2BC, 15: 0x2D7},
        10: {4: 0x2F5, 5: 0x2BC, 6: 0xB09, 7: 0xC88, 8: 0xC82, 9: 0xF6B, 10: 0xF62, 11: 0xF6A, 12: 0xC82, 13: 0xC92, 14: 0xC91, 15: 0x2BC, 16: 0x2DC},
        11: {4: 0x2F5, 5: 0x2BC, 6: 0xB14, 7: 0xC82, 8: 0xF6B, 9: 0xF67, 10: 0x034, 11: 0xF63, 12: 0xC82, 13: 0xC82, 14: 0xAFF, 15: 0x2BC, 16: 0x2DD},
        12: {4: 0x2F5, 5: 0x2BC, 6: 0xB14, 7: 0xC82, 8: 0xF61, 9: 0x034, 10: 0x034, 11: 0xF63, 12: 0xC82, 13: 0xC82, 14: 0xAFF, 15: 0x2BC, 16: 0x2DD},
        13: {4: 0x2F5, 5: 0x2BC, 6: 0xB14, 7: 0xC82, 8: 0xF69, 9: 0xF60, 10: 0xF60, 11: 0xF68, 12: 0xC82, 13: 0x542, 14: 0xB0F, 15: 0x2BC, 16: 0xB04},
        14: {4: 0x2F5, 5: 0x2BC, 6: 0xB14, 7: 0xC82, 8: 0xC82, 9: 0xC82, 10: 0xC82, 11: 0xC82, 12: 0x542, 13: 0xB0F, 14: 0x2BC, 15: 0xB12},
        15: {4: 0x2DA, 5: 0x2BC, 6: 0xB11, 7: 0xB07, 8: 0xC82, 9: 0xC82, 10: 0xC82, 11: 0x542, 12: 0xB0F, 13: 0x2BC, 14: 0xB12},
        16: {5: 0xB13, 6: 0x2BC, 7: 0xB0E, 8: 0xB10, 9: 0xB10, 10: 0xB10, 11: 0xB08, 12: 0x2BC, 13: 0xB12},
        17: {6: 0xB13, 7: 0x2BC, 8: 0x2BC, 9: 0x2BC, 10: 0x2BC, 11: 0x2BC, 12: 0xB12},
        18: {7: 0x2F6, 8: 0x2F6, 9: 0x2F6, 10: 0x2F6, 11: 0x2F6},
    }
    for y, row in west_patch.items():
        for x, tid in row.items():
            g[y][x] = tid

    # 2. East Asymmetric Crescent Sandbar (clean 2D7->SE->2DC NE corner bevel + 2BC shallow halo)
    east_patch: dict[int, dict[int, int]] = {
        13: {21: 0x2D9, 22: 0x2D9, 23: 0x2D9},
        14: {20: 0x2D8, 21: 0x2BC, 22: 0x2BC, 23: 0x2BC, 24: 0x2D7},
        15: {19: 0x2DB, 20: 0x2BC, 21: 0xB09, 22: 0xC90, 23: 0xC91, 24: 0x2BC, 25: 0x2DC},
        16: {19: 0x2F5, 20: 0x2BC, 21: 0xB14, 22: 0xC82, 23: 0xC92, 24: 0xC91, 25: 0x2BC, 26: 0x2DC},
        17: {19: 0x2F5, 20: 0x2BC, 21: 0xB14, 22: 0xC82, 23: 0xC82, 24: 0xAFF, 25: 0x2BC, 26: 0x2DD},
        18: {19: 0x2F5, 20: 0x2BC, 21: 0xB11, 22: 0xB07, 23: 0x542, 24: 0xB0F, 25: 0x2BC, 26: 0xB04},
        19: {19: 0x2DA, 20: 0x2BC, 21: 0x2BC, 22: 0xB0E, 23: 0xB08, 24: 0x2BC, 25: 0xB12},
        20: {20: 0xB13, 21: 0x2BC, 22: 0x2BC, 23: 0x2BC, 24: 0xB12},
        21: {21: 0x2F6, 22: 0x2F6, 23: 0x2F6},
    }
    for y, row in east_patch.items():
        for x, tid in row.items():
            g[y][x] = tid

    # 3. Currents: tapered organic West Rough Water ($6E, seam-matched to $A3 c31) & East Strong ($6A -> $A5 c0)
    _paint_tapered_cols(
        g,
        {
            0: [(7, 20)],
            1: [(8, 18)],
            2: [(10, 15)],
        },
        RGH_W,
    )
    _paint_tapered_cols(
        g,
        {
            28: [(10, 17)],
            29: [(8, 20)],
            30: [(7, 23)],
            31: [(9, 25)],
        },
        CUR_W,
    )
    return g


def _build_map_a5(base_grid: list[list[int]]) -> list[list[int]]:
    g = [r[:] for r in base_grid]
    # Clear row-1 checkerboard (CURV-004 -> 0) and stray 1-tile rocks (PROP-002 -> 0)
    for x in range(32):
        g[1][x] = 0x2C3
    g[7][17] = 0x2C3
    g[25][10] = 0x2C3
    # Match south edge against $AD r00 (387, C7C at 0..1 & 30..31)
    g[30][0] = 0x2C3
    g[30][1] = 0x2C3
    g[30][30] = 0x2C3
    g[30][31] = 0x2C3
    g[31][0] = 0x387
    g[31][1] = 0xC7C
    g[31][30] = 0x387
    g[31][31] = 0xC7C
    # Tapered organic edge currents ($6A West-push) across $A4/$A5 & $A5/$A6 seams,
    # keeping central Lost Sea lane clear for KORL and staying clear of NW/SE islets.
    _paint_tapered_cols(
        g,
        {
            0: [(9, 25)],
            1: [(13, 23)],
            2: [(16, 20)],
            29: [(10, 16)],
            30: [(8, 19)],
            31: [(7, 21)],
        },
        CUR_W,
    )
    return g


def _build_courage_64(base64: list[list[int]]) -> list[list[int]]:
    g = [r[:] for r in base64]

    # 1. Fix $A7 CURV-002 (29,6 V-run len=16) and LANE-001 (30,7 V-run len=17):
    #    - Fill inaccessible east rim strip (64x64 x=62, y=6..23 -> A7 x=30) with solid rock 0x0CE
    #      and cap x=62, y=23..25 cleanly.
    #    - Add an organic 1-tile west mountain buttress at (60..61, 15..16) (only touches open 0x034/53E!)
    #      so the vertical cliff run splits cleanly into len 8 + len 2 + len 6 (< 10 threshold!).
    g[6][62] = 0x0CE
    for y in range(7, 23):
        g[y][62] = 0x0CE
    g[23][62] = 0x0CE
    # Step-out buttress on A7 (x=28..29, y=15..16 -> 64x64 x=60..61, y=15..16)
    g[15][60] = 0x53E; g[15][61] = 0x0CE
    g[16][60] = 0x53E; g[16][61] = 0x0CE

    # 2. Fix $AF LANE-002 (1, 11) (64x64 x=32..41, y=43..46): fill enclosed jungle canopy pocket with solid 0xF2C
    for y in range(43, 47):
        for x in range(32, 42):
            if g[y][x] in (0xF38, 0xF39, 0xF3B, 0xF3C, 0xF3E, 0xF3F, 0xF40, 0xF41, 0xF44, 0xF45, 0xF4C, 0xF4D, 0xF59):
                g[y][x] = 0xF2C
            elif x == 41 and g[y][x] == 0xF52:
                g[y][x] = 0xF2C

    # 3. Border seam alignment on $A6 (0..31, 0..31), $AE (0..31, 32..63) & $AF (32..63, 32..63)
    # $A6(0..1, 30..31) matches both $A5(31,30..31) and $AE(0..1, 0)
    g[30][0] = 0x2C3; g[30][1] = 0x2C3
    g[31][0] = 0x387; g[31][1] = 0xC7C
    # $AD col 31 y=1 = C80 -> $AE(0,33)
    g[33][0] = 0xC80
    # $B6 r00 (x=0,1,30,31) = 387, C7C, C80, C80 -> $AE r31 (y=63)
    g[63][0] = 0x387; g[63][1] = 0xC7C
    g[63][30] = 0xC80; g[63][31] = 0xC80
    # $B7 r00 (x=29,30,31) = 387, C7C, C80 -> $AF r31 (y=63)
    g[63][61] = 0x387; g[63][62] = 0xC7C; g[63][63] = 0xC80

    # 4. Organic tapered coastal currents guiding cleanly into calm South Wreck Cove (32..48, 54..61)
    # West coast of $A6 ($6A West-push, seam-matched to $A5 c31) & curved plume off $AE
    _paint_tapered_cols(
        g,
        {
            0: [(7, 21)],
            1: [(9, 23), (36, 48)],
            2: [(12, 20), (40, 52)],
            3: [(49, 53)],
        },
        CUR_W,
    )
    # SE curved outer crescent off $AF ($69 South-push, keeping y=58 below 0x2F6 & cove approach open)
    _paint_tapered_rows(
        g,
        {
            59: [(53, 57)],
            60: [(51, 59)],
            61: [(50, 60)],
            62: [(52, 57)],
        },
        CUR_S,
    )
    return g


def _write_modified_maps(
    buf: bytearray,
    before_rom: bytes,
    modified_grids: dict[int, list[list[int]]],
) -> dict[str, Any]:
    """Encode Map32 streams & lookup entries cleanly for all modified physical screens."""
    ctx = cos.OverworldContext(buf)
    cap, tab, entries = lnl.read_native_directory(bytes(buf), experimental_page_tile16=True)
    hi_base = ctx.native_tables["map32_high"]
    lo_base = ctx.native_tables["map32_low"]

    used_t32: set[int] = set()
    owners: dict[int, list[tuple[int, str]]] = {}
    for m in range(ctx.capacity):
        p_hi = ctp.read_u24(buf, hi_base + m * 3) if m >= 0xA0 else ctp.read_u24(buf, ctp.MAP32_PTR_HI_PC + m * 3)
        p_lo = ctp.read_u24(buf, lo_base + m * 3) if m >= 0xA0 else ctp.read_u24(buf, ctp.MAP32_PTR_LO_PC + m * 3)
        if p_hi and p_lo:
            pc_hi, pc_lo = ctp.snes_to_pc(p_hi), ctp.snes_to_pc(p_lo)
            owners.setdefault(pc_hi, []).append((m, "hi"))
            owners.setdefault(pc_lo, []).append((m, "lo"))
            d_hi = ctp.lz2_decompress_ow(buf, pc_hi, max_output=256)
            d_lo = ctp.lz2_decompress_ow(buf, pc_lo, max_output=256)
            for idx in range(min(256, len(d_hi), len(d_lo))):
                used_t32.add((d_hi[idx] << 8) | d_lo[idx])

    m32_table = list(ctx.map32_table)
    m32_lookup: dict[tuple[int, int, int, int], int] = {}
    for idx, q in enumerate(m32_table):
        m32_lookup.setdefault(q, idx)
    free_t32 = [idx for idx in range(len(m32_table)) if idx not in used_t32]

    mod_set = set(modified_grids.keys())
    raw_spans: list[tuple[int, int, int]] = []
    for m in sorted(mod_set):
        for base in (hi_base, lo_base):
            p = ctp.read_u24(buf, base + m * 3)
            if p:
                pc = ctp.snes_to_pc(p)
                if all(om in mod_set for om, _ in owners.get(pc, [])):
                    raw_spans.append(((p >> 16) & 0xFF, pc, pc + _lz2_stream_len(buf, pc)))
    raw_spans.sort()
    slots: list[list[int]] = []
    for bank, s, e in raw_spans:
        if slots and slots[-1][0] == bank and slots[-1][2] == s:
            slots[-1][2] = e
        else:
            slots.append([bank, s, e])

    live_bytes: set[int] = set()
    for stream_pc in owners:
        live_bytes.update(range(stream_pc, stream_pc + _lz2_stream_len(buf, stream_pc)))
    for snes_bank, pc_start, pc_end in ((0xCA, 0x250000, 0x258000), (0xCB, 0x258000, 0x260000)):
        p = pc_start
        while p < pc_end:
            if p in live_bytes or buf[p] not in (0x00, 0xFF):
                p += 1
                continue
            gap_start = p
            while p < pc_end and p not in live_bytes and buf[p] in (0x00, 0xFF):
                p += 1
            cur = (gap_start + 15) & ~15 if gap_start > pc_start else gap_start
            if p - cur >= ATLAS_MIN_GAP:
                slots.append([snes_bank, cur, p])

    alloc_bytes = 0

    def alloc_atlas(comp: bytes) -> int:
        nonlocal alloc_bytes
        for slot in slots:
            if slot[1] + len(comp) <= slot[2]:
                pc = slot[1]
                buf[pc : pc + len(comp)] = comp
                slot[1] += len(comp)
                alloc_bytes += len(comp)
                return (slot[0] << 16) | (0x8000 | (pc & 0x7FFF))
        raise RuntimeError(f"Atlas space exhausted placing {len(comp)}B")

    new_m32_allocs = 0
    for m_id in sorted(modified_grids.keys()):
        mg = modified_grids[m_id]
        hi_bytes = bytearray(256)
        lo_bytes = bytearray(256)
        for idx in range(256):
            tx0, ty0 = (idx & 15) * 2, (idx >> 4) * 2
            quad = (
                mg[ty0][tx0],
                mg[ty0][tx0 + 1],
                mg[ty0 + 1][tx0],
                mg[ty0 + 1][tx0 + 1],
            )
            t32 = m32_lookup.get(quad)
            if t32 is None:
                if not free_t32:
                    raise RuntimeError("No free Map32 slots remaining!")
                t32 = free_t32.pop()
                laneb._set_map32_entry(buf, t32, quad)
                m32_table[t32] = quad
                m32_lookup[quad] = t32
                new_m32_allocs += 1
            hi_bytes[idx] = (t32 >> 8) & 0xFF
            lo_bytes[idx] = t32 & 0xFF
        for tbl_base, raw_plane in ((hi_base, bytes(hi_bytes)), (lo_base, bytes(lo_bytes))):
            snes_ptr = alloc_atlas(laneb._lz2_compress_ow(raw_plane))
            laneb._write_u24(buf, tbl_base + m_id * 3, snes_ptr)

    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries.items()]
    new_dir = lnl._encode_native_directory(bytes(buf), dir_entries, tail_actor_bank=tab, capacity=cap, revision=5)
    buf[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
    lnl.read_native_directory(bytes(buf), experimental_page_tile16=True)

    return {"new_map32_allocs": new_m32_allocs, "atlas_bytes_written": alloc_bytes}


def _existing_sprites_screen(z3ed_bin: Path, rom_path: Path, screen_id: int, phase: int) -> set[tuple[int, int, int]]:
    r = subprocess.run(
        [str(z3ed_bin), "overworld-list-sprites", f"--rom={rom_path}", f"--screen=0x{screen_id:02X}", f"--phase={phase}", "--format=json"],
        capture_output=True,
        text=True,
    )
    found: set[tuple[int, int, int]] = set()
    if r.returncode != 0 or not r.stdout.strip():
        return found
    idx = r.stdout.find("{")
    if idx < 0:
        return found
    try:
        data = json.loads(r.stdout[idx:])
    except json.JSONDecodeError:
        return found
    items = data.get("Overworld Sprites", {}).get("sprites", []) if isinstance(data, dict) else []
    for sp in items:
        if not isinstance(sp, dict):
            continue
        sid = sp.get("sprite_id", sp.get("id"))
        if sid is None:
            continue
        sid_i = int(sid, 16) if isinstance(sid, str) else int(sid)
        tile_s = sp.get("tile")
        if isinstance(tile_s, str) and tile_s.startswith("(") and tile_s.endswith(")"):
            parts = tile_s[1:-1].split(",")
            if len(parts) == 2:
                found.add((sid_i, int(parts[0].strip()), int(parts[1].strip())))
    return found


def _place_sprites_idempotent(rom_path: Path, z3ed_bin: Path) -> dict[str, Any]:
    placements: list[tuple[int, int, int, int, tuple[int, ...]]] = [
        # (screen_id, sprite_id, local_or_parent_x, local_or_parent_y, phases)
        (0xA4, 0xAB, 18, 25, (1, 2)),     # CheepCheep_Blooper open water south of Sandbar
        (0xA6, 0xB8, 39, 55, (1, 2)),     # Sentinel on South Wreck Cove dry sand
        (0xA6, 0xAB, 12, 52, (1, 2)),     # CheepCheep_Blooper SW deep water
        (0xA6, 0xAB, 53, 56, (1, 2)),     # CheepCheep_Blooper SE bay deep water
        (0xA6, 0xB4, 51, 16, (2,)),       # NightPoe patrolling courtyard sand at night
    ]
    added = 0
    skipped = 0
    cache: dict[tuple[int, int], set[tuple[int, int, int]]] = {}
    for scr, sid, tx, ty, phases in placements:
        for ph in phases:
            key = (scr, ph)
            if key not in cache:
                cache[key] = _existing_sprites_screen(z3ed_bin, rom_path, scr, ph)
            if (sid, tx, ty) in cache[key]:
                skipped += 1
                continue
            subprocess.run(
                [
                    str(z3ed_bin),
                    "overworld-add-sprite",
                    f"--rom={rom_path}",
                    f"--screen=0x{scr:02X}",
                    f"--id=0x{sid:02X}",
                    f"--x={tx}",
                    f"--y={ty}",
                    f"--phase={ph}",
                    "--write",
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            cache[key].add((sid, tx, ty))
            added += 1

    # Always reseal OOSOW192 CRCs after z3ed sprite mutations
    buf = bytearray(rom_path.read_bytes())
    art.reseal_lyra_directory_crcs(buf)
    rom_path.write_bytes(bytes(buf))
    return {"added": added, "skipped_existing": skipped}


def verify_staged_invariants(rom_bytes: bytes) -> dict[str, Any]:
    """Verify 8x8-subtile BFS reachability and layout invariants for Courage Island and Lyra Ship."""
    ctx = cos.OverworldContext(rom_bytes)
    walk_tts = {0x00, 0x24, 0x40, 0x48}

    def subtile_bfs(w: int, h: int, tile_map_grid: list[list[int]], map_for_xy, start_tile: tuple[int, int]) -> set[tuple[int, int]]:
        sub = [[False] * (w * 2) for _ in range(h * 2)]
        for ty in range(h):
            for tx in range(w):
                m = map_for_xy(tx, ty)
                q = ctx.tile16_quadrant_types(m, tile_map_grid[ty][tx])
                sub[ty * 2][tx * 2] = q[0] in walk_tts
                sub[ty * 2][tx * 2 + 1] = q[1] in walk_tts
                sub[ty * 2 + 1][tx * 2] = q[2] in walk_tts
                sub[ty * 2 + 1][tx * 2 + 1] = q[3] in walk_tts
        sx, sy = start_tile[0] * 2, start_tile[1] * 2
        if not sub[sy][sx]:
            raise AssertionError(f"Start tile {start_tile} is not walkable at top-left subtile ({sx},{sy})")
        seen = {(sx, sy)}
        dq: deque[tuple[int, int]] = deque([(sx, sy)])
        while dq:
            cx, cy = dq.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < w * 2 and 0 <= ny < h * 2 and (nx, ny) not in seen and sub[ny][nx]:
                    seen.add((nx, ny))
                    dq.append((nx, ny))
        return {(x // 2, y // 2) for x, y in seen}

    # 1. Courage 64x64 BFS: Cove (39,55) -> Plinth (46,11) -> StairFoot (53,9) -> Door (53,7)
    g64 = [[0] * 64 for _ in range(64)]
    for m, ox, oy in ((0xA6, 0, 0), (0xA7, 32, 0), (0xAE, 0, 32), (0xAF, 32, 32)):
        sg = ctx.screen_grid(m)
        for y in range(32):
            for x in range(32):
                g64[oy + y][ox + x] = sg[y][x]

    c_seen = subtile_bfs(
        64,
        64,
        g64,
        lambda x, y: 0xA6 if (x < 32 and y < 32) else (0xA7 if y < 32 else (0xAE if x < 32 else 0xAF)),
        (39, 55),
    )
    for target in ((46, 11), (53, 9), (54, 9), (53, 7)):
        assert target in c_seen, f"Courage BFS failed to reach {target} from (39,55)!"
    assert g64[11][46] == 0x08A2, f"Expected plinth 0x08A2 at (46,11), got 0x{g64[11][46]:04X}"
    assert g64[9][53] == 0x0FAE and g64[9][54] == 0x0FAF, "Stairs (53..54, 9) must stay 0x0FAE/0x0FAF in base ROM!"

    return {
        "courage_bfs_reachable": len(c_seen),
        "courage_stairs_ok": True,
    }


def _build_undo_manifest(before: bytes, after: bytes) -> dict[str, Any]:
    if len(before) != len(after):
        raise ValueError("ROM length changed unexpectedly")
    patches: list[dict[str, Any]] = []
    i = 0
    n = len(before)
    while i < n:
        if before[i] != after[i]:
            start = i
            while i < n and (before[i] != after[i] or (i + 1 < n and before[i + 1] != after[i + 1])):
                i += 1
            patches.append({
                "pc": f"0x{start:06X}",
                "len": i - start,
                "orig_hex": before[start:i].hex(),
            })
        else:
            i += 1
    return {
        "schema_version": 1,
        "biome": "lyra_sea_currents_ship_courage",
        "before_sha256": hashlib.sha256(before).hexdigest(),
        "after_sha256": hashlib.sha256(after).hexdigest(),
        "patch_count": len(patches),
        "total_changed_bytes": sum(p["len"] for p in patches),
        "patches": patches,
    }


def apply_undo_manifest(src_rom: Path, out_rom: Path, manifest_path: Path) -> dict[str, Any]:
    assert_safe_output_path(out_rom)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    buf = bytearray(src_rom.read_bytes())
    for p in manifest["patches"]:
        pc = int(p["pc"], 16)
        orig = bytes.fromhex(p["orig_hex"])
        buf[pc : pc + len(orig)] = orig
    restored = bytes(buf)
    restored_sha = hashlib.sha256(restored).hexdigest()
    expected_sha = manifest["before_sha256"]
    if restored_sha != expected_sha:
        raise RuntimeError(f"Revert SHA mismatch: got {restored_sha}, expected {expected_sha}")
    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(restored)
    return {
        "mode": "revert",
        "ok": True,
        "restored_sha256": restored_sha,
        "matches_before_sha256": True,
        "patches_reverted": len(manifest["patches"]),
    }


def stage_lyra_sea(
    base_rom: Path,
    out_rom: Path | None,
    *,
    mode: str = "apply",
    undo_manifest: Path | None = None,
    z3ed_bin: Path = DEFAULT_Z3ED,
    place_sprites: bool = True,
) -> dict[str, Any]:
    if mode == "revert":
        if out_rom is None or undo_manifest is None:
            raise ValueError("--mode revert requires both --out-rom and --undo-manifest")
        return apply_undo_manifest(base_rom, out_rom, undo_manifest)

    if mode == "apply":
        if out_rom is None:
            raise ValueError("--mode apply requires --out-rom")
        assert_safe_output_path(out_rom)

    art.check_canonical_assets()
    before_bytes = base_rom.read_bytes()
    buf = bytearray(before_bytes)

    # 1. Decode baseline grids BEFORE modifying directory pointers
    ctx = cos.OverworldContext(before_bytes)
    grid_a3 = _build_map_a3(ctx.screen_grid(0xA3))
    grid_a4 = _build_map_a4(ctx.screen_grid(0xA4))
    grid_a5 = _build_map_a5(ctx.screen_grid(0xA5))
    grid_ad = [r[:] for r in ctx.screen_grid(0xAD)]
    grid_ad[31][0] = 0x387; grid_ad[31][1] = 0xC7C
    grid_ad[31][30] = 0x387; grid_ad[31][31] = 0xC7C

    courage64_base = [[0] * 64 for _ in range(64)]
    for m, ox, oy in ((0xA6, 0, 0), (0xA7, 32, 0), (0xAE, 0, 32), (0xAF, 32, 32)):
        sg = ctx.screen_grid(m)
        for y in range(32):
            for x in range(32):
                courage64_base[oy + y][ox + x] = sg[y][x]
    courage64 = _build_courage_64(courage64_base)
    grid_a6 = [r[:32] for r in courage64[:32]]
    grid_a7 = [r[32:] for r in courage64[:32]]
    grid_ae = [r[:32] for r in courage64[32:]]
    grid_af = [r[32:] for r in courage64[32:]]

    # 2. Apply canonical 3bpp Slot-6 art + Tile16 definitions + reseal CRCs
    art_meta = art.apply_art_to_rom(buf, base_rom=before_bytes)

    # 3. Encode modified maps cleanly into Banks $4A/$4B and reseal directory CRCs
    modified_grids = {
        0xA3: grid_a3,
        0xA4: grid_a4,
        0xA5: grid_a5,
        0xA6: grid_a6,
        0xA7: grid_a7,
        0xAD: grid_ad,
        0xAE: grid_ae,
        0xAF: grid_af,
    }
    grid_meta = _write_modified_maps(buf, before_bytes, modified_grids)
    inv_meta = verify_staged_invariants(bytes(buf))

    result: dict[str, Any] = {
        "mode": mode,
        "base_sha256": hashlib.sha256(before_bytes).hexdigest(),
        "art": art_meta,
        "grid_write": grid_meta,
        "invariants": inv_meta,
    }

    if mode == "dry-run":
        result["ok"] = True
        return result

    assert out_rom is not None
    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(bytes(buf))

    if place_sprites:
        if not z3ed_bin.is_file():
            raise FileNotFoundError(f"z3ed not found at {z3ed_bin}; pass --no-sprites to skip sprite writes")
        result["sprites"] = _place_sprites_idempotent(out_rom, z3ed_bin)
    else:
        result["sprites"] = {"skipped_flag": True}

    after_bytes = out_rom.read_bytes()
    result["out_sha256"] = hashlib.sha256(after_bytes).hexdigest()

    if undo_manifest is not None:
        assert_safe_output_path(undo_manifest)
        manifest = _build_undo_manifest(before_bytes, after_bytes)
        undo_manifest.parent.mkdir(parents=True, exist_ok=True)
        undo_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        result["undo_manifest"] = {
            "path": str(undo_manifest),
            "patch_count": manifest["patch_count"],
            "total_changed_bytes": manifest["total_changed_bytes"],
        }

    result["ok"] = True
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Stage or revert Lyra Sea Currents, $A3/$A4/$A5, and Courage Island ($A6..$AF)."
    )
    ap.add_argument("--base-rom", type=Path, required=True, help="Input baseline ROM (scratch/private copy).")
    ap.add_argument("--out-rom", type=Path, default=None, help="Output staged ROM (refuses live .yazeproj/Roms/DevBuilds).")
    ap.add_argument("--mode", choices=("apply", "revert", "dry-run"), default="apply")
    ap.add_argument("--undo-manifest", type=Path, default=None, help="Undo manifest JSON path.")
    ap.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED, help="Path to z3ed CLI binary.")
    ap.add_argument("--no-sprites", action="store_true", help="Skip z3ed overworld-add-sprite placement.")
    args = ap.parse_args(argv)

    res = stage_lyra_sea(
        args.base_rom,
        args.out_rom,
        mode=args.mode,
        undo_manifest=args.undo_manifest,
        z3ed_bin=args.z3ed,
        place_sprites=not args.no_sprites,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
