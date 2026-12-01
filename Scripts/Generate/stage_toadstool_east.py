#!/usr/bin/env python3
"""Stage Toadstool Woods East (OW $22) + the Snowpeak Swordsmiths (OW $03) on a
PRIVATE ROM copy.

Sections (--sections, default all):
  smithy03  OW $03 Mount Snowpeak east pocket (scawful pick B, 2026-11-27): the
            freestanding $22 Swordsmiths lodge (house cols 4..11, rows 2..10 on
            $22) moves to $03 cols 22..29, rows 16..24, door $00FB/$00FC at
            (25..26,24) opening onto the dirt trail. Two trees and the bushes and
            rocks under the body become snow ($0034); the 5x3 pocket above the
            chimney is plain snow. 71 cells, layout from
            .scratch/smithy-plans/report.json (candidate "03").
            Graphics (Fix A through a clone): Snowpeak slot 4 loads the new
            world-0 OOSG sheet $EC instead of $37. $EC = $37 plus the 20 non-blank chars
            of $64 (the lodge's log gable, chimney cap and roof trim): 13 keep
            their index, 7 move to blank $37 indices (RELOC below) because their
            native index is used by the $37 horizon/bridge art. The 10 lodge
            Tile16s that read a moved char are re-pointed in place
            (REPOINT_IDS); after glade22 they are used on $03 only (asserted).
            The slot-4 byte changes on all five maps that load $37 ($03-$07),
            not just $03: when only $03 differs, every $03<->$04 crossing turns
            into a mosaic fade-out/reload instead of a scroll (Mesen2, 2026-11-27,
            headless_runs/integrate-r3-20261127/scroll_03_04). $EC only fills
            chars that are blank in $37 and unused by $03-$07 (grids, overlay
            streams; asserted), so $04-$07 render byte-identical with it.
            `--isolate-03` writes $03 only (accepts the mosaic crossing).
            Sheet source: Data/graphics/snowpeak_smithy/gEC.txt (`--emit-sheet`
            rewrites it) + the source_sprite_sheets.json entry. Writes the slot-4
            byte $37->$EC in each ZS pool row (PC $14049C/$1404A4/$1404AC/$1404B4/
            $1404BC) and Lyra directory gfx row (directory CRCs resealed).
            Entrance $64 (row 99, room $0121) moves from $22 tile $048E to $03
            tile $0BB2 (col 25, row 23; door cells one row below). Room $0121
            has no UnderworldExitData row: the exit restores the cached entrance,
            so no exit table write. Needs glade22 in the same run or already
            applied (the house must be gone from $22 before the re-points).
  glade22   OW $22 -> Toadstool Woods East. Removes the smithy house, yard
            fences and chimney smoke (the $D1 entry at (7,3), phases 1/2, becomes a
            Puffstool $B1 at (12,7), in place), then repaints
            the NW quadrant from a band mask with $22's own green canopy
            grammar (3-row B6/1C/4E period, TOP/BOT rows on y%3==0, edge and
            concave-corner Tile16s mined from $22): a north canopy tongue down
            to row 6, a west-band bulge, and a forest glade (cols 5..14,
            rows 4..15) that opens east to the crossroads and south to the
            $21 path. A burrow mouth ($0918/$0919 over $091A/$091B, the
            formation of entrance $23 on $25) sits under the canopy at
            cols 7..8, rows 7..8 as the future entrance into OOSR $0147.
            No new Tile16 IDs. Does not touch ow-toadstool's cols 23..26
            rows 28..31.
  check29   OW $29: read-only guard. Asserts the NE orange tree (cols 20..23,
            rows 4..7) is the canonical deku stamp and LostWoodsSquirrel $5A
            is at (29,11) in phases 1/2. Writes nothing.

Safety:
  - Refuses to write the live project ROM or anything under Roms/.
  - Every changed cell and table byte asserts its before value.
  - Cells go through `z3ed overworld-set-tiles --write` (verified readback).
  - The $D1 smoke entry is rewritten in place (same length) as a Puffstool in
    the glade; the three sprite pointer tables must stay byte-identical.
  - Prints every ROM PC range written outside z3ed.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Build"))
sys.path.insert(0, str(ROOT / "Scripts/Tools"))
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
import check_overworld_seams as cos  # noqa: E402

LIVE_PROJECT_ROM = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
PINNED_Z3ED = Path.home() / ".yaze/qualified/c3281ef0e2e28389fb985bd39c84cf1bfe4b8b5d/z3ed"

# ---------------------------------------------------------------------------
# smithy03
# ---------------------------------------------------------------------------
# (map, x, y, before, after); generated from .scratch/smithy-plans/cand03_fixed.changes.json
# against the 68f81c68 lineage ($03 is not touched by any earlier stager).
SMITHY03 = [(0x03, x, y, b, a) for x, y, b, a in [
    (23, 13, 0x074D, 0x0034), (24, 13, 0x074E, 0x0034), (25, 13, 0x074F, 0x0034), (26, 13, 0x0750, 0x0034),
    (23, 14, 0x0751, 0x00E1), (24, 14, 0x0753, 0x0034), (25, 14, 0x0755, 0x0034), (26, 14, 0x0759, 0x0034),
    (23, 15, 0x075A, 0x0034), (24, 15, 0x075B, 0x0034), (25, 15, 0x075C, 0x0034), (26, 15, 0x075F, 0x0034),
    (23, 16, 0x0763, 0x0034), (24, 16, 0x0764, 0x06EB), (25, 16, 0x076D, 0x06EC), (26, 16, 0x079F, 0x071E),
    (27, 16, 0x01E8, 0x071C),
    (24, 17, 0x0034, 0x06F3), (25, 17, 0x0034, 0x06F4), (26, 17, 0x021B, 0x06F5), (27, 17, 0x01E8, 0x070D),
    (24, 18, 0x0034, 0x0718), (25, 18, 0x0034, 0x0719), (26, 18, 0x01E8, 0x0713), (27, 18, 0x0034, 0x0715),
    (22, 19, 0x021B, 0x0700), (23, 19, 0x01E8, 0x0726), (24, 19, 0x01E8, 0x06F8), (25, 19, 0x01E8, 0x06F9),
    (26, 19, 0x0034, 0x0711), (27, 19, 0x0034, 0x0701), (28, 19, 0x0034, 0x0727), (29, 19, 0x0034, 0x071A),
    (22, 20, 0x0034, 0x06FE), (23, 20, 0x0034, 0x06FF), (24, 20, 0x0034, 0x070E), (25, 20, 0x0034, 0x070F),
    (26, 20, 0x0034, 0x06FC), (27, 20, 0x0034, 0x0723), (28, 20, 0x00E1, 0x06FA), (29, 20, 0x0034, 0x06F1),
    (22, 21, 0x0034, 0x0706), (23, 21, 0x0034, 0x0707), (24, 21, 0x0034, 0x0716), (25, 21, 0x074D, 0x0717),
    (26, 21, 0x074E, 0x0704), (27, 21, 0x074F, 0x0705), (28, 21, 0x0750, 0x0702), (29, 21, 0x0034, 0x06FD),
    (21, 22, 0x01E8, 0x0034), (22, 22, 0x01E8, 0x0724), (23, 22, 0x0036, 0x070A), (24, 22, 0x01E8, 0x070C),
    (25, 22, 0x0751, 0x0714), (26, 22, 0x0753, 0x0708), (27, 22, 0x0755, 0x0712), (28, 22, 0x0759, 0x072A),
    (29, 22, 0x01E8, 0x06FB),
    (22, 23, 0x0036, 0x0724), (23, 23, 0x01E8, 0x0709), (24, 23, 0x0036, 0x0720), (25, 23, 0x075A, 0x0721),
    (26, 23, 0x075B, 0x0722), (27, 23, 0x075C, 0x0725), (28, 23, 0x075F, 0x0709), (29, 23, 0x0034, 0x06FB),
    (24, 24, 0x0034, 0x070B), (25, 24, 0x0763, 0x00FB), (26, 24, 0x0764, 0x00FC), (27, 24, 0x076D, 0x0710),
    (28, 24, 0x079F, 0x0034),
]]
SMITHY_MAP = 0x03
SMITHY_DOOR = ((25, 24, 0x00FB), (26, 24, 0x00FC))

ENT_ROW = 99                      # vanilla entrance row for entrance $64
ENT_SCREEN_PC = 0x0DB96F + ENT_ROW * 2
ENT_TILE_PC = 0x0DBA71 + ENT_ROW * 2
ENT_ID_PC = 0x0DBB73 + ENT_ROW
ENT_BEFORE = (0x0022, 0x048E, 0x64)
ENT_AFTER = (0x0003, ((23 << 6) | 25) << 1, 0x64)   # $0BB2 = col 25, row 23

# $03-only slot-4 clone of $37 (OOSG world 0).
SMITHY_SHEET_ID = 0xEC
SMITHY_SLOT = 4
SMITHY_BASE_SHEET = 0x37
HOUSE_SRC_SHEET = 0x64
SMITHY_SHEET_TXT = ROOT / "Data/graphics/snowpeak_smithy/gEC.txt"
SNOWPEAK_GFX_ROW = bytes([0xE7, 0x2D, 0x3C, 0xFF, 0x37, 0x2E, 0xFF, 0x5B])
SLOT4_ROWS = {0x03: SNOWPEAK_GFX_ROW, 0x04: SNOWPEAK_GFX_ROW, 0x05: SNOWPEAK_GFX_ROW,
              0x06: bytes([0xE7, 0x2D, 0x3C, 0xE8, 0x37, 0xE9, 0xF4, 0x5B]),   # Glacia $06 custom slots 3/5/6
              0x07: SNOWPEAK_GFX_ROW}
SMITHY_SLOT_PC = 0x140480 + SMITHY_MAP * 8 + SMITHY_SLOT   # $14049C, ZS pool row the game reads
LYRA_GFX_FAMILY = 6
RELOC = {0x10B: 0x101, 0x10D: 0x10A, 0x11D: 0x10F, 0x12C: 0x11F,
         0x12D: 0x12A, 0x13B: 0x13A, 0x13D: 0x13F}
REPOINT_IDS = (0x6EB, 0x6EC, 0x6F4, 0x6F5, 0x713, 0x715, 0x718, 0x719, 0x71C, 0x71E)
RED_BRICK_IDS = (
    0x6EB, 0x6EC, 0x6F1, 0x6F3, 0x6F4, 0x6F5, 0x6F8, 0x6F9, 0x6FA, 0x6FB,
    0x6FC, 0x6FD, 0x6FE, 0x6FF, 0x700, 0x701, 0x702, 0x704, 0x705, 0x706,
    0x707, 0x708, 0x709, 0x70A, 0x70B, 0x70C, 0x70D, 0x70E, 0x70F, 0x710,
    0x711, 0x712, 0x713, 0x714, 0x715, 0x716, 0x717, 0x718, 0x719, 0x71A,
    0x71C, 0x71E, 0x720, 0x721, 0x722, 0x723, 0x724, 0x725, 0x726, 0x727,
    0x72A,
)


def smithy_sheet_chars(rom: bytes) -> list[tuple[int, ...]]:
    import scene_intent_common as sic
    sh = sic.decode_sheet_chars(rom, [SMITHY_BASE_SHEET, HOUSE_SRC_SHEET])
    out, src = list(sh[SMITHY_BASE_SHEET]), sh[HOUSE_SRC_SHEET]
    used = [0x100 + i for i, t in enumerate(src) if any(t)]
    if len(used) != 20:
        sys.exit(f"sheet ${HOUSE_SRC_SHEET:02X} has {len(used)} non-blank chars, expected 20")
    for c in used:
        d = RELOC.get(c, c)
        if any(out[d - 0x100]):
            sys.exit(f"sheet ${SMITHY_BASE_SHEET:02X} char ${d:03X} is not blank")
        out[d - 0x100] = src[c - 0x100]
    return out


def chars_to_grid(chars: list[tuple[int, ...]]) -> list[list[int]]:
    grid = [[0] * 128 for _ in range(32)]
    for i, t in enumerate(chars):
        for y in range(8):
            for x in range(8):
                grid[(i // 16) * 8 + y][(i % 16) * 8 + x] = t[y * 8 + x]
    return grid


def smithy_sheet_check(rom: bytes, emit: bool) -> str:
    """Return the decoded sha256 of $EC; (re)write gEC.txt when emit, else require it current."""
    import hashlib
    import sheet_codec
    grid = chars_to_grid(smithy_sheet_chars(rom))
    raw = sheet_codec.grid_to_sheet(grid)
    digest = hashlib.sha256(raw).hexdigest()
    if emit:
        SMITHY_SHEET_TXT.parent.mkdir(parents=True, exist_ok=True)
        moved = " ".join(f"${a:03X}->${b:03X}" for a, b in RELOC.items())
        SMITHY_SHEET_TXT.write_text(
            f"# OOSG world-0 sheet ${SMITHY_SHEET_ID:02X}: OW $03 slot-4 copy of sheet ${SMITHY_BASE_SHEET:02X} plus the 20\n"
            f"# non-blank chars of sheet ${HOUSE_SRC_SHEET:02X} (Swordsmiths lodge gable/chimney); moved: {moved}.\n"
            "# Generated by Scripts/Generate/stage_toadstool_east.py --emit-sheet; do not hand-edit.\n"
            + sheet_codec.grid_to_text(grid))
        print(f"wrote {SMITHY_SHEET_TXT.relative_to(ROOT)} (decoded_sha256 {digest})")
    if not SMITHY_SHEET_TXT.exists() or sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(SMITHY_SHEET_TXT.read_text())) != raw:
        sys.exit(f"{SMITHY_SHEET_TXT.relative_to(ROOT)} is missing or stale; run with --emit-sheet")
    spec = json.loads((ROOT / "Data/graphics/source_sprite_sheets.json").read_text())
    entry = [e for e in spec["sheets"] if e.get("global_sheet", "").upper() == f"0X{SMITHY_SHEET_ID:02X}"
             and 0 in e.get("worlds", []) and not e.get("flag")]
    if not entry or entry[0]["decoded_sha256"] != digest:
        sys.exit(f"source_sprite_sheets.json world-0 ${SMITHY_SHEET_ID:02X} entry missing or decoded_sha256 != {digest}")
    return digest


def smithy_target_chars() -> set[int]:
    return {RELOC.get(c, c) for c in (0x102, 0x103, 0x10B, 0x10C, 0x10D, 0x112, 0x113, 0x11B, 0x11C, 0x11D,
                                      0x120, 0x121, 0x12B, 0x12C, 0x12D, 0x130, 0x131, 0x13B, 0x13C, 0x13D)}


def slot4_safety(ctx: cos.OverworldContext, rom: bytes, maps) -> list[str]:
    """Maps that will load $EC must not draw any of the 20 filled chars (lodge cells excepted)."""
    import check_tile16_pins as ctp
    lodge = {t for _m, _x, _y, _b, t in SMITHY03}
    refs = ctp.extract_overlay_stream_refs(rom)
    bad = []
    for m in maps:
        tids = {t for row in ctx.screen_grid(m) for t in row}
        if m == SMITHY_MAP:
            tids -= lodge
        tids |= {t for t, users in refs.items() if f"ov{m:02X}" in users}
        hit = sorted({w & 0x3FF for t in tids for w in ctx.tile16_words(m, t)} & smithy_target_chars())
        if hit:
            bad.append(f"${m:02X} draws $EC-filled chars " + " ".join(f"${c:03X}" for c in hit))
    return bad


def smithy_repoints(ctx: cos.OverworldContext) -> list[dict]:
    """Re-point relocated $EC chars AND flip pal 2 -> pal 7 (live Row 7 HI red brick) on the 51 $03-only Smithy Tile16s."""
    defs = []
    for tid in RED_BRICK_IDS:
        ws = ctx.tile16_words(SMITHY_MAP, tid)
        nw = []
        for w in ws:
            if tid in REPOINT_IDS and (w & 0x3FF) in RELOC:
                w = (w & ~0x3FF) | RELOC[w & 0x3FF]
            if ((w >> 10) & 7) == 2:
                w = (w & ~(7 << 10)) | (7 << 10)
            nw.append(w)
        nw_t = tuple(nw)
        if tid in REPOINT_IDS and all((a & 0x3FF) == (b & 0x3FF) for a, b in zip(ws, nw_t)):
            sys.exit(f"Tile16 ${tid:03X} reads no relocated char (already re-pointed?)")
        defs.append({"id": f"0x{tid:03X}", "quads": [f"0x{w:04X}" for w in nw_t]})
    house = {t for _m, _x, _y, _b, t in SMITHY03}
    for tid in sorted(house - set(REPOINT_IDS)):
        if any((w & 0x3FF) in RELOC for w in ctx.tile16_words(SMITHY_MAP, tid)):
            sys.exit(f"lodge Tile16 ${tid:03X} reads a relocated char but is not in REPOINT_IDS")
    return defs


def repoint_users(ctx: cos.OverworldContext) -> dict[int, list[int]]:
    users: dict[int, list[int]] = {}
    for m in range(0xC0):
        try:
            g = ctx.screen_grid(m)
        except Exception:
            continue
        hit = sorted({t for row in g for t in row} & set(RED_BRICK_IDS))
        if hit:
            users[m] = hit
    return users


def write_slot_byte(rom: bytearray, m: int, slot: int, before: int, after: int, row: bytes) -> list[str]:
    """ZS pool row byte + Lyra directory gfx row byte (CRC resealed)."""
    import struct
    import lyra_native_loaders as lnl
    pc = 0x140480 + m * 8 + slot
    out = []
    if rom[pc - slot:pc - slot + 8] != row:
        sys.exit(f"${m:02X} ZS gfx row @PC {pc - slot:06X} is {rom[pc - slot:pc - slot + 8].hex()}, expected {row.hex()}")
    capacity, bank, entries = lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)
    lyra_pc = lnl.pc(entries[LYRA_GFX_FAMILY][0]) + m * 8 + slot
    if rom[lyra_pc - slot:lyra_pc - slot + 8] != row:
        sys.exit(f"${m:02X} Lyra gfx row @PC {lyra_pc - slot:06X} differs from {row.hex()}")
    rom[pc] = after
    out.append(f"PC 0x{pc:06X} ${m:02X} slot-{slot} sheet (ZS pool) ${before:02X}->${after:02X}")
    rom[lyra_pc] = after
    revision = struct.unpack_from("<H", rom, lnl.DIRECTORY_PC + 8)[0]
    sealed = lnl._encode_native_directory(bytes(rom), [(eid, a, r) for eid, (a, r) in entries.items()],
                                          tail_actor_bank=bank, capacity=capacity, revision=revision)
    rom[lnl.DIRECTORY_PC:lnl.DIRECTORY_PC + len(sealed)] = sealed
    lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)  # CRC re-check
    out.append(f"PC 0x{lyra_pc:06X} ${m:02X} slot-{slot} sheet (Lyra directory) ${before:02X}->${after:02X}; "
               f"directory resealed at PC 0x{lnl.DIRECTORY_PC:06X}")
    return out


def entrance_patch(rom: bytearray) -> list[str]:
    scr = rom[ENT_SCREEN_PC] | rom[ENT_SCREEN_PC + 1] << 8
    tile = rom[ENT_TILE_PC] | rom[ENT_TILE_PC + 1] << 8
    eid = rom[ENT_ID_PC]
    if (scr, tile, eid) == ENT_AFTER:
        return []
    if (scr, tile, eid) != ENT_BEFORE:
        sys.exit(f"entrance row {ENT_ROW} drift: got screen {scr:04X} tile {tile:04X} id {eid:02X}")
    rom[ENT_SCREEN_PC:ENT_SCREEN_PC + 2] = ENT_AFTER[0].to_bytes(2, "little")
    rom[ENT_TILE_PC:ENT_TILE_PC + 2] = ENT_AFTER[1].to_bytes(2, "little")
    return [f"PC 0x{ENT_SCREEN_PC:06X}..0x{ENT_SCREEN_PC + 1:06X} entrance screen $0022->$0003",
            f"PC 0x{ENT_TILE_PC:06X}..0x{ENT_TILE_PC + 1:06X} entrance tile $048E->$0BB2"]


def check_no_room_0121_exit(rom: bytes) -> None:
    for i in range(0x4F):
        if (rom[0x15D8A + i * 2] | rom[0x15D8A + i * 2 + 1] << 8) == 0x0121:
            sys.exit(f"room $0121 has exit row {i}: move it too before staging")


# ---------------------------------------------------------------------------
# glade22: band-mask canopy painter ($22 green canopy grammar)
# ---------------------------------------------------------------------------
# Column phase is anchored per mass: the first interior column after a left
# edge is index 0, and a right edge follows index 1 (e.g. "0089 001C 001D 0076").
# The NW masses share the west band's anchor, index = (x - 1) % 3, so edges sit
# on columns with x % 3 == 0 (3, 6, 9, 12), matching the authored $22 masses.
B6 = (0x00B6, 0x00AF, 0x0071)     # row y%3 == 0, mass above and below
R1C = (0x001C, 0x001D, 0x001E)    # y%3 == 1
R4E = (0x004E, 0x004F, 0x00D6)    # y%3 == 2
TOP = (0x0014, 0x0015, 0x0016)    # y%3 == 0, open above
BOT = (0x009B, 0x009C, 0x009D)    # y%3 == 0, open below
EDGE_L = {"B6": 0x00AE, "1C": 0x0089, "4E": 0x00F1, "TOP": 0x00B0, "BOT": 0x009A}  # open on the left
EDGE_R = {"B6": 0x00B9, "1C": 0x0076, "4E": 0x00D9, "TOP": 0x00A8, "BOT": 0x0095}  # open on the right
CONCAVE_BL, CONCAVE_BR = 0x0250, 0x022F   # interior B6 cell next to a BOT cell

# Mass bands per column: band k covers rows 3k+1, 3k+2 and the half rows 3k / 3k+3.
# Band -1 is $1A's canopy above row 0.
BANDS = {c: {-1, 0, 1, 2, 3, 4} for c in range(0, 4)}       # west band, right edge col 3
BANDS.update({c: {-1, 0, 1, 3} for c in (4, 5, 6)})          # north tongue + west bulge (edge col 6)
BANDS.update({c: {-1, 0, 1} for c in (7, 8, 9)})             # north tongue, right edge col 9
BANDS.update({c: {-1, 0} for c in (10, 11, 12)})
BANDS.update({c: {-1, 0, 4} for c in (13, 14)})
BANDS[15] = {-1, 0, 1, 4, 5}   # existing centre mass (not painted, neighbour only)
PAINT = [(x, y) for x in range(0, 10) for y in range(0, 16) if (x, y) != (0, 15)] + \
        [(x, y) for x in range(10, 15) for y in range(0, 15) if not (x >= 13 and y >= 12)]

GROUND = {0x0034, 0x00E1, 0x00E2, 0x0240, 0x0241, 0x003A, 0x006C, 0x009E, 0x009F, 0x017C,
          0x00A3, 0x00C6, 0x0179, 0x00AD, 0x00A1, 0x00AC}


def bands(x: int) -> set[int]:
    if x < 0:
        return BANDS[0]
    return BANDS.get(x, set())


def cell_kind(x: int, y: int):
    """None if open, else 'B6'/'1C'/'4E'/'TOP'/'BOT'."""
    b = bands(x)
    k, p = divmod(y, 3)
    if p == 0:
        up, down = (k - 1) in b, k in b
        if up and down:
            return "B6"
        if down:
            return "TOP"
        if up:
            return "BOT"
        return None
    if k not in b:
        return None
    return "1C" if p == 1 else "4E"


def paint(x: int, y: int) -> int | None:
    kind = cell_kind(x, y)
    if kind is None:
        return None
    left, right = cell_kind(x - 1, y), cell_kind(x + 1, y)
    if left is None:
        return EDGE_L[kind]
    if right is None:
        return EDGE_R[kind]
    xi = (x - 1) % 3
    if kind == "TOP":
        return TOP[xi]
    if kind == "BOT":
        return BOT[xi]
    if kind == "1C":
        return R1C[xi]
    if kind == "4E":
        return R4E[xi]
    if left == "BOT":
        return CONCAVE_BL
    if right == "BOT":
        return CONCAVE_BR
    return B6[xi]


BURROW = {(7, 7): 0x0918, (8, 7): 0x0919, (7, 8): 0x091A, (8, 8): 0x091B}
GLADE_PROPS = {
    # leaf litter at the burrow mouth, sun dapples, stump landmark
    (5, 7): 0x00E1, (9, 9): 0x00E2, (5, 13): 0x00E2,
    (11, 5): 0x0240, (12, 5): 0x0241, (13, 7): 0x003A, (14, 7): 0x0240,
    (7, 10): 0x0240, (8, 10): 0x0241,
    (10, 9): 0x078C, (11, 9): 0x078D, (12, 9): 0x0098,
    (10, 10): 0x008E, (11, 10): 0x008F, (12, 10): 0x0099,
}
# Yard fences / posts outside the painted block (rows 16..20).
FENCE_CLEAR = {(4, 16): 0x0334, (5, 16): 0x010B, (6, 16): 0x010B, (9, 16): 0x0334,
               (4, 17): 0x0EF2, (4, 18): 0x0EF4, (2, 19): 0x0109, (3, 19): 0x066B,
               (4, 19): 0x0334, (2, 20): 0x0334, (3, 20): 0x0104, (4, 20): 0x0108}
TOADSTOOL_KEEP = [(x, y) for x in range(23, 27) for y in range(28, 32)]
SMOKE_SPRITE = 0xD1   # chimney smoke at (7,3), phases 1 and 2


def glade22(ctx: cos.OverworldContext) -> list[tuple]:
    g = ctx.screen_grid(0x22)
    edits = []
    for x, y in PAINT:
        old = g[y][x]
        new = paint(x, y)
        if new is None:
            new = old if old in GROUND else 0x0034
        new = BURROW.get((x, y), GLADE_PROPS.get((x, y), new))
        if new != old:
            edits.append((0x22, x, y, old, new))
    for (x, y), before in FENCE_CLEAR.items():
        edits.append((0x22, x, y, before, 0x0034))
    keep = {(x, y) for _m, x, y, _b, _a in edits}
    clash = keep & set(TOADSTOOL_KEEP)
    if clash:
        sys.exit(f"glade22 would touch ow-toadstool cells {sorted(clash)}")
    return edits


# Snapshot of the $22 NW block on the 68f81c68 lineage (before.sfc / after.sfc).
def glade22_expected_before() -> dict[tuple[int, int], int]:
    rows = {
        0: "0071 00B6 00AF 022F 009B 009C 009D 009B 009C 009D 009B 009C 0250 00B6 00AF",
        1: "001E 001C 001D 0076 00E1 00E2 0034 00E1 00E2 0034 00E1 00E2 0089 001C 001D",
        2: "00D6 004E 004F 00D9 0240 0241 06EB 06EC 071E 071C 0240 0241 00F1 004E 004F",
        3: "0071 00B6 00AF 00B9 003A 0240 06F3 06F4 06F5 070D 003A 0240 009A 009B 009C",
        4: "001E 001C 001D 0076 0034 0034 0718 0719 0713 0715 0034 0034 0109 0240 0241",
        5: "00D6 004E 004F 00D9 0700 0726 06F8 06F9 0711 0701 0727 071A 0109 003A 0240",
        6: "0071 00B6 00AF 00B9 06FE 06FF 070E 070F 06FC 0723 06FA 06F1 0109 0034 0034",
        7: "001E 001C 001D 0076 0706 0707 0716 0717 0704 0705 0702 06FD 0109 0034 0034",
        8: "00D6 004E 004F 00D9 0724 070A 070C 0714 0708 0712 072A 06FB 0109 0034 0034",
        9: "0071 00B6 00AF 00B9 0724 0709 0720 0721 0722 0725 0709 06FB 0109 0034 0034",
        10: "001E 001C 001D 0076 0334 010B 070B 00FB 00FC 0710 0334 010B 010B 0034 0240",
        11: "00D6 004E 004F 00D9 0180 0034 0034 0102 0103 0034 0034 0034 0034 0034 003A",
        12: "0071 00B6 00AF 00B9 0180 00E2 0034 009E 009F 017C 0034 0034 0034 00B0 0014",
        13: "001E 001C 001D 0076 0180 00E1 009E 00A3 00C6 0179 0034 0240 0241 0089 001C",
        14: "00D6 004E 004F 00D9 0180 0034 00AD 00A1 00C6 00AC 0034 003A 0240 00F1 004E",
        15: "009C 009B 009C 0095 0180 0034 0034 00AD 00AC 0034",
    }
    return {(x, y): int(v, 16) for y, r in rows.items() for x, v in enumerate(r.split())}


# ---------------------------------------------------------------------------
# check29 (read-only)
# ---------------------------------------------------------------------------
ORANGE_TREE = [(0x0369, 0x036A, 0x036B, 0x036C), (0x036F, 0x0370, 0x0371, 0x0372),
               (0x0376, 0x0377, 0x0378, 0x0379), (0x009A, 0x0366, 0x0367, 0x0095)]


def check29(ctx: cos.OverworldContext) -> list[str]:
    g = ctx.screen_grid(0x29)
    got = [tuple(g[4 + r][20 + c] for c in range(4)) for r in range(4)]
    out = []
    out.append("orange tree (20..23,4..7): " + ("canonical deku stamp" if got == ORANGE_TREE else f"DIFFERS {got}"))
    for ph in (1, 2):
        spr = ctx.read_sprites(0x29, ph)
        out.append(f"phase {ph} squirrel $5A at (29,11): {(29, 11, 0x5A) in spr}")
    return out


# ---------------------------------------------------------------------------
def find_z3ed() -> str:
    env = os.environ.get("OOS_Z3ED_BIN")
    if env:
        return env
    if PINNED_Z3ED.exists():
        return str(PINNED_Z3ED)
    out = subprocess.run(
        ["bash", "-c", f'source "{ROOT}/Scripts/Build/z3ed_locator.sh" && oos_find_z3ed "{ROOT}"'],
        capture_output=True, text=True, check=True)
    return out.stdout.strip().splitlines()[-1]


def guard(path: Path) -> None:
    p = path.resolve()
    if LIVE_PROJECT_ROM.exists() and p == LIVE_PROJECT_ROM.resolve():
        sys.exit("refusing to write the live project ROM")
    if "Roms" in p.parts or p.name == "rom":
        sys.exit(f"refusing to write {p}")


def run_json(cmd: list[str]) -> dict:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[1]} failed rc={proc.returncode}: {proc.stderr[-800:]}\n{proc.stdout[-800:]}")
    i = proc.stdout.find("{")
    return json.loads(proc.stdout[i:]) if i >= 0 else {}


SPRITE_PTR_TABLES = (0x141438, 0x141578, 0x1416B8)   # ZS phase 0/1/2 pointer tables ($28:9438/9578/96B8)
SMOKE_NEW = (7, 12, 0xB1)   # (y, x, id): Puffstool, already in $22's p1/p2 lists, in the glade


def retarget_smoke(rom: bytearray) -> list[str]:
    """Rewrite the $22 chimney-smoke entry (y=3,x=7,$D1) in place, same length.

    Pointer tables and every other list byte stay identical (asserted in main).
    """
    import check_tile16_pins as ctp
    done = []
    for ph in (1, 2):
        ptr = ctp.read_u16(rom, SPRITE_PTR_TABLES[ph] + 0x22 * 2)
        p = ctp.snes_to_pc(0x090000 | ptr)
        hit = None
        while rom[p] != 0xFF:
            if (rom[p] & 0x3F, rom[p + 1] & 0x3F, rom[p + 2]) == (3, 7, SMOKE_SPRITE) and not (rom[p] | rom[p + 1]) & 0xC0:
                hit = p
                break
            if (rom[p], rom[p + 1], rom[p + 2]) == SMOKE_NEW:
                hit = -1
                break
            p += 3
        if hit is None:
            sys.exit(f"$22 phase {ph}: smoke entry (7,3,$D1) not found")
        if hit < 0:
            continue
        rom[hit:hit + 3] = bytes(SMOKE_NEW)
        done.append(f"PC 0x{hit:06X}..0x{hit + 2:06X} $22 phase {ph} sprite (7,3,$D1) -> (12,7,$B1 Puffstool)")
    return done


# $03 phase-1 Thunder Ghost $CD stands at (27,19), inside the lodge body; move it
# (same list slot, same length) to open snow east of the lodge.
GHOST_OLD = (19, 27, 0xCD)   # (y, x, id)
GHOST_NEW = (18, 30, 0xCD)


def retarget_ghost(rom: bytearray) -> list[str]:
    import check_tile16_pins as ctp
    ptr = ctp.read_u16(rom, SPRITE_PTR_TABLES[1] + SMITHY_MAP * 2)
    p = ctp.snes_to_pc(0x090000 | ptr)
    while rom[p] != 0xFF:
        entry = (rom[p], rom[p + 1], rom[p + 2])
        if entry == GHOST_NEW:
            return []
        if entry == GHOST_OLD:
            rom[p:p + 3] = bytes(GHOST_NEW)
            return [f"PC 0x{p:06X}..0x{p + 2:06X} $03 phase 1 sprite $CD (27,19) -> (30,18) (was inside the lodge)"]
        p += 3
    sys.exit("$03 phase 1: Thunder Ghost entry (27,19,$CD) not found")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--sections", default="smithy03,glade22,check29")
    ap.add_argument("--emit-sheet", action="store_true", help="(re)write Data/graphics/snowpeak_smithy/gEC.txt")
    ap.add_argument("--isolate-03", action="store_true", help="load $EC on $03 only (mosaic $03<->$04 crossing)")
    args = ap.parse_args()
    guard(args.out)
    sections = args.sections.split(",")
    z3ed = find_z3ed()
    started = time.time()

    base = args.base.read_bytes()
    ctx = cos.OverworldContext(base, ROOT)
    edits: list[tuple] = []
    if "smithy04" in sections:
        sys.exit("smithy04 (the $04 cliff door) was rejected 2026-11-27; use smithy03")
    if "smithy03" in sections:
        check_no_room_0121_exit(base)
        smithy_sheet_check(base, args.emit_sheet)
        slot_maps = (SMITHY_MAP,) if args.isolate_03 else tuple(SLOT4_ROWS)
        for m in slot_maps:
            pc = 0x140480 + m * 8 + SMITHY_SLOT
            if base[pc] != SMITHY_BASE_SHEET:
                sys.exit(f"${m:02X} slot-4 byte @PC {pc:06X} is {base[pc]:02X}, expected 37")
        unsafe = slot4_safety(ctx, base, slot_maps)
        if unsafe:
            sys.exit("slot-4 $EC safety:\n  " + "\n  ".join(unsafe))
        if "glade22" not in sections and ctx.screen_grid(0x22)[2][6] == 0x06EB:
            sys.exit("smithy03 needs glade22 (the $22 lodge must be removed before the re-points)")
        repoint_defs = smithy_repoints(ctx)
        edits += SMITHY03
    if "glade22" in sections:
        exp = glade22_expected_before()
        g = ctx.screen_grid(0x22)
        drift = [f"(x{x},y{y}) expected {v:04X} got {g[y][x]:04X}" for (x, y), v in exp.items() if g[y][x] != v]
        if drift:
            sys.exit("$22 NW drift:\n  " + "\n  ".join(drift))
        edits += glade22(ctx)
    bad = []
    for m, x, y, before, _after in edits:
        got = ctx.screen_grid(m)[y][x]
        if got != before:
            bad.append(f"${m:02X} ({x},{y}) expected {before:04X} got {got:04X}")
    if bad:
        sys.exit("base drift:\n  " + "\n  ".join(bad))

    if args.out.resolve() != args.base.resolve():
        shutil.copyfile(args.base, args.out)
    report = []
    with tempfile.TemporaryDirectory() as td:
        if edits:
            changes = Path(td) / "changes.json"
            changes.write_text(json.dumps([
                {"map": f"0x{m:02X}", "x": x, "y": y, "tile": f"0x{after:04X}"} for m, x, y, _b, after in edits]))
            r = run_json([z3ed, "overworld-set-tiles", f"--rom={args.out}", "--changes", str(changes),
                          "--write", "--format", "json"])
            info = r.get("Overworld Tiles Write", r)
            print("set-tiles:", {k: info.get(k) for k in ("verified_grid", "bytes_outside_save_ranges", "readback_mismatches")})
            if not info.get("verified_grid") or int(info.get("readback_mismatches", -1)) != 0:
                sys.exit("set-tiles safety check failed")
        if "smithy03" in sections:
            dp = Path(td) / "repoint.json"
            dp.write_text(json.dumps(repoint_defs))
            tmp = Path(td) / "repoint.sfc"
            r = run_json([z3ed, "overworld-tile16-define", f"--rom={args.out}", f"--defs={dp}", f"--out={tmp}"])
            print("tile16-define (re-point):", {k: r.get(k) for k in ("problem_count", "lyra_layout", "defined")})
            shutil.copyfile(tmp, args.out)
            report.append("re-pointed Tile16 " + " ".join(d["id"] for d in repoint_defs) + " in place")
    rom = bytearray(args.out.read_bytes())
    if "glade22" in sections:
        report += retarget_smoke(rom)
    if "smithy03" in sections:
        report += entrance_patch(rom)
        report += retarget_ghost(rom)
        for m in slot_maps:
            report += write_slot_byte(rom, m, SMITHY_SLOT, SMITHY_BASE_SHEET, SMITHY_SHEET_ID, SLOT4_ROWS[m])
    args.out.write_bytes(rom)
    for t in SPRITE_PTR_TABLES:
        if rom[t:t + 0x140] != base[t:t + 0x140]:
            sys.exit(f"sprite pointer table PC 0x{t:06X} changed")

    out = cos.OverworldContext(args.out.read_bytes(), ROOT)
    for m, x, y, _b, after in edits:
        if out.screen_grid(m)[y][x] != after:
            sys.exit(f"readback ${m:02X} ({x},{y}) != {after:04X}")
    if "smithy03" in sections:
        ents = [e for e in out.read_entrances() if e["entrance_id"] == 0x64]
        if [(e["map_id"], e["local_tile_x"], e["local_tile_y"]) for e in ents] != [(0x03, 25, 23)]:
            sys.exit(f"entrance $64 readback wrong: {ents}")
        g3 = out.screen_grid(SMITHY_MAP)
        if any(g3[y][x] != t for x, y, t in SMITHY_DOOR):
            sys.exit("smithy door cells are not $00FB/$00FC at (25..26,24)")
        for d in repoint_defs:
            if list(out.tile16_words(SMITHY_MAP, int(d["id"], 16))) != [int(w, 16) for w in d["quads"]]:
                sys.exit(f"re-point readback mismatch for Tile16 {d['id']}")
        users = repoint_users(out)
        if set(users) != {SMITHY_MAP}:
            sys.exit("re-pointed lodge Tile16s are used outside $03: "
                     + ", ".join(f"${m:02X}:{[hex(t) for t in v]}" for m, v in users.items()))
        if any(rom[0x140480 + m * 8 + SMITHY_SLOT] != SMITHY_SHEET_ID for m in slot_maps):
            sys.exit("slot-4 byte readback wrong")
        unsafe = slot4_safety(out, bytes(rom), slot_maps)
        if unsafe:
            sys.exit("slot-4 $EC safety after staging:\n  " + "\n  ".join(unsafe))
        report.append(f"entrance $64 -> $03 (25,23), door (25..26,24); re-pointed IDs used only on $03; slot 4 = "
                      f"${SMITHY_SHEET_ID:02X} on " + " ".join(f"${m:02X}" for m in slot_maps))
    if "check29" in sections:
        report += check29(out)
    # z3ed writes *_backup_* copies next to the ROM; drop the ones this run made.
    for b in args.out.parent.glob(args.out.name + "_backup_*"):
        if b.stat().st_mtime >= started - 1:
            b.unlink()
    by_map: dict[int, int] = {}
    for m, *_ in edits:
        by_map[m] = by_map.get(m, 0) + 1
    print("cells changed:", {f"${m:02X}": n for m, n in sorted(by_map.items())})
    for line in report:
        print(" -", line)
    final = args.out.read_bytes()
    print("PC ranges written (differing bytes merged across gaps <= $400; z3ed map repacks included):")
    spans: list[list[int]] = []
    for k in range(len(final)):
        if final[k] != base[k]:
            if spans and k - spans[-1][1] <= 0x400:
                spans[-1][1] = k
                spans[-1][2] += 1
            else:
                spans.append([k, k, 1])
    for a, b, n in spans:
        print(f"  {a:06X}-{b:06X} ({n} B differ)")
    print(f"staged -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
