#!/usr/bin/env python3
"""Lane B Staged Proposal: Special OW Deku Village Polish (SW $A8/$A9) & MM Deku/River Zora Cast.

STRICTLY DRY-RUN / ISOLATED STAGING ONLY:
  - NEVER writes live ~/Zelda/Projects/.../*.yazeproj or Roms/!
  - Only writes inside an explicit isolated `--work-dir` copy (and supports `--mode revert`).
  - Existing Tail Palace maps (OW $2E / OW $2F) remain 100% untouched.

Technical Contract:
  - Target graphics: Private Sheet $2B (area_graphics=$40, slot 4 -> global Tile8 $100..$13F),
    verified free across all 4 sharing maps (OW $2E/$2F + SW $A8/$A9) with zero writes to $2E/$2F.
  - Packs 11 verified-free, pixel-blank Tile8 slots in Sheet $2B whose native
    OverworldTileTypes already match their semantics (0 edits to PC_TILETYPE):
      * $0A (tt=$00 walkable): Carved Mossy Stepping Flagstone ($09DD, Pal 3 HI)
      * $0B, $1B (tt=$22 walkable): Minish Cap Swamp Fern & Blossom Tuft ($09DC, Pal 3 HI)
      * $08, $27 (tt=$02 solid): Carved Deku Royal Totem Top ($09D9, Pal 4 HI)
      * $28, $37 (tt=$02 solid): Carved Deku Royal Totem Pedestal Base ($09DA, Pal 4 HI)
      * $38, $1A (tt=$02/$01 solid): Broad-Leaf Swamp Bush ($09DB, Pal 4 HI)
      * $39, $18 (tt=$01/$02 solid): Ring-Grained Mossy Stump Marker ($09DE, Pal 4 HI)
  - Compresses modified Sheet $2B with lz2 into verified-free, ASM-unowned
    Bank $5C high tail (PC $2E7000..$2E7FFF, SNES $DC:F000+; 26 KB above
    dungeon pot-item streams at $2E0000..$2E08C6) and updates both legacy +
    ZSOW sheet pointer tables. (NEVER writes ASM-owned Bank $62
    [Masks/minish_shrine_pots.asm + Dungeons/ship_c3_somaria_chest.asm] or
    Bank $63 [kits.asm + wall_profiles.asm] — RETRO Change I verified!)
  - Allocates 6 globally unused, unpinned Tile16 IDs ($09D9-$09DE).
  - Applies curated, walkability-verified lived-in Deku Village layout on
    SW $A8/$A9 (Royal Deku Pavilion, Market Hummock, 2 Canopy Hover Trial
    Islets, Butler Canopy Perch, 4 Deku Flower launch pads on 0x0AA3 plinths,
    $A9 <-> $B1 south pass gx=44..47) + 15-sprite Day+Night roster + OW $2D
    Phase 2 solid-statue sprite fixes, leaving OW $2E/$2F 100% untouched.
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402

DEFAULT_SOURCE_PROJ = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
REF_SWAMP1 = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MCGFX/Swamp1.png")
REF_SWAMP2 = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MCGFX/Swamp2.png")

# ASM-unowned Bank $5C high tail (PC $2E7000..$2E7FFF, SNES $DC:F000..$DC:FFFF).
# RETRO Change I verified: Bank $62 is ASM-owned by Masks/minish_shrine_pots.asm
# ($62:8000) & Dungeons/ship_c3_somaria_chest.asm ($62:C000) and Bank $63 is
# ASM-owned by kits.asm/wall_profiles.asm, so neither may host ROM-packed sheets.
SHEET_2B_PACK_PC_START = 0x2E7000
SHEET_2B_PACK_PC_END = 0x2E8000
SHEET_2B_ID = 0x2B
NEW_TILE16_IDS = (0x09D9, 0x09DA, 0x09DB, 0x09DC, 0x09DD, 0x09DE)
TARGET_MAPS = (0xA8, 0xA9)
SHEET_2B_SHARED_MAPS = (0x2E, 0x2F, 0xA8, 0xA9)

# Verified free & pixel-blank local chars inside Sheet $2B (global Tile8 = $100 + c)
# paired with their existing OverworldTileTypes byte (0 PC_TILETYPE mutations!).
RESERVED_2B_CHARS: dict[str, int] = {
    "moss_flag_q": 0x0A,     # tt=$00 walkable
    "wild_tuft_tl": 0x0B,    # tt=$22 walkable
    "wild_tuft_bl": 0x1B,    # tt=$22 walkable
    "totem_top_tl": 0x08,    # tt=$02 solid
    "totem_top_bl": 0x27,    # tt=$02 solid
    "totem_bot_tl": 0x28,    # tt=$02 solid
    "totem_bot_bl": 0x37,    # tt=$02 solid
    "fern_bush_tl": 0x38,    # tt=$02 solid
    "fern_bush_bl": 0x1A,    # tt=$01 solid
    "moss_stump_tl": 0x39,   # tt=$01 solid
    "moss_stump_bl": 0x18,   # tt=$02 solid
}

# Deterministic fallback pixel art (3BPP indices 1..7, H-symmetric left 8 cols for crisp reuse).
# Matches Swamp1.png / Swamp2.png Minish Cap props quantized cleanly to Pal Row 3 HI & Pal Row 4 HI.
FALLBACK_TOTEM_TOP_16X8LEFT: tuple[str, ...] = (
    "77777111",
    "57711665",
    "77123656",
    "71234321",
    "71233221",
    "51652256",
    "71565265",
    "71232232",
    "71233233",
    "71243222",
    "71653221",
    "51567222",
    "71223332",
    "71233222",
    "77122233",
    "77111111",
)

FALLBACK_TOTEM_BOT_16X8LEFT: tuple[str, ...] = (
    "77712334",
    "57712344",
    "55712333",
    "75712233",
    "77712332",
    "77165232",
    "51665233",
    "51567122",
    "71751233",
    "77112344",
    "77712333",
    "57712233",
    "57157122",
    "71657111",
    "71756777",
    "77111111",
)

FALLBACK_FERN_BUSH_16X8LEFT: tuple[str, ...] = (
    "55551111",
    "55116655",
    "51666665",
    "16655665",
    "16557555",
    "15577756",
    "15665566",
    "16655557",
    "15557755",
    "15771557",
    "51715655",
    "51156657",
    "55175577",
    "75117771",
    "77711117",
    "57777775",
)

FALLBACK_WILD_TUFT_16X8LEFT: tuple[str, ...] = (
    "77777677",
    "77676367",
    "76373436",
    "77334543",
    "76233432",
    "77622326",
    "77716261",
    "76771177",
    "77763776",
    "76345367",
    "77234326",
    "77623267",
    "77712176",
    "77671777",
    "77777767",
    "77777777",
)

# Exact Pal 3 HI ramp matching 0x0AA3 mossy stone (7=deep moss, 6=grout, 2=bevel, 3=sage stone, 4=speck)
FALLBACK_MOSS_FLAG_8X8: tuple[str, ...] = (
    "76666666",
    "67222226",
    "62333333",
    "62332233",
    "62323333",
    "62323433",
    "62333332",
    "62333322",
)

FALLBACK_MOSS_STUMP_16X8LEFT: tuple[str, ...] = (
    "55511111",
    "55144433",
    "51433223",
    "14322344",
    "14323432",
    "13234221",
    "13233212",
    "16522222",
    "15651122",
    "17513212",
    "17134223",
    "17123322",
    "71722332",
    "71756221",
    "77175651",
    "57711111",
)


def _refuse_if_unsafe_target(path: Path) -> None:
    """Fail-closed safety guard: never write live Zelda/Projects/*.yazeproj or Roms/."""
    resolved = path.resolve()
    live_proj = (Path.home() / "Zelda/Projects").resolve()
    repo_roms = (ROOT / "Roms").resolve()
    main_repo = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()
    if resolved == live_proj or live_proj in resolved.parents:
        raise PermissionError(f"REFUSED: {resolved} is inside live Zelda/Projects directory")
    if resolved == repo_roms or repo_roms in resolved.parents:
        raise PermissionError(f"REFUSED: {resolved} is inside shared Roms/ directory")
    if resolved == main_repo or (main_repo in resolved.parents and resolved != ROOT.resolve()):
        raise PermissionError(f"REFUSED: {resolved} is inside main checkout {main_repo}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_u16(buf: bytearray, off: int, val: int) -> None:
    struct.pack_into("<H", buf, off, val & 0xFFFF)


def _write_u24(buf: bytearray, off: int, val: int) -> None:
    buf[off] = val & 0xFF
    buf[off + 1] = (val >> 8) & 0xFF
    buf[off + 2] = (val >> 16) & 0xFF


def _lz2_compress_ow(raw: bytes) -> bytes:
    """Overworld Map32 LZ2 compressor matching $00:E878 (big-endian cmd 4 offset)."""
    n = len(raw)
    out = bytearray()
    raw_buf = bytearray()

    def flush_raw() -> None:
        idx = 0
        while idx < len(raw_buf):
            chunk = raw_buf[idx : idx + 32]
            out.append(len(chunk) - 1)  # cmd 0 (hdr = 0..31)
            out.extend(chunk)
            idx += 32
        raw_buf.clear()

    i = 0
    while i < n:
        # Try RLE run (cmd 1: 3+ identical bytes, up to 32)
        run = 1
        while i + run < n and raw[i + run] == raw[i] and run < 32:
            run += 1
        if run >= 3:
            flush_raw()
            out.append((1 << 5) | (run - 1))
            out.append(raw[i])
            i += run
            continue

        # Try alternating 2-byte pattern (cmd 2: 4+ bytes)
        if i + 3 < n and raw[i] != raw[i + 1]:
            pair_len = 2
            while i + pair_len < n and raw[i + pair_len] == raw[i + (pair_len & 1)] and pair_len < 32:
                pair_len += 1
            if pair_len >= 4:
                flush_raw()
                out.append((2 << 5) | (pair_len - 1))
                out.append(raw[i])
                out.append(raw[i + 1])
                i += pair_len
                continue

        # Try incrementing sequence (cmd 3: 3+ bytes)
        inc_len = 1
        while i + inc_len < n and raw[i + inc_len] == ((raw[i] + inc_len) & 0xFF) and inc_len < 32:
            inc_len += 1
        if inc_len >= 3:
            flush_raw()
            out.append((3 << 5) | (inc_len - 1))
            out.append(raw[i])
            i += inc_len
            continue

        # Try back-copy (cmd 4, big-endian 16-bit source offset into decoded buffer)
        best_off, best_len = 0, 0
        if i >= 4:
            max_l = min(32, n - i)
            for off in range(0, i):
                l = 0
                while l < max_l and raw[off + l] == raw[i + l]:
                    l += 1
                if l > best_len:
                    best_off, best_len = off, l
                    if best_len == 32:
                        break
        if best_len >= 4:
            flush_raw()
            out.append((4 << 5) | (best_len - 1))
            out.append((best_off >> 8) & 0xFF)
            out.append(best_off & 0xFF)
            i += best_len
            continue

        raw_buf.append(raw[i])
        i += 1
        if len(raw_buf) == 32:
            flush_raw()

    flush_raw()
    out.append(0xFF)
    return bytes(out)


def _set_map32_entry(rom: bytearray, t32: int, quads: tuple[int, int, int, int]) -> None:
    """Write one Tile32 -> (TL, TR, BL, BR) entry into packed Map32 tables cleanly."""
    exp32 = len(rom) >= 0x200000 and rom[ctp.MAP32_EXP_FLAG_PC] != 0x04
    addrs = ctp.MAP32_EXPANDED_PCS if exp32 else ctp.MAP32_VANILLA_PCS
    g, s = divmod(t32, 4)
    for qi, val in enumerate(quads):
        p = addrs[qi] + g * 6
        rom[p + s] = val & 0xFF
        hi_nibble = (val >> 8) & 0x0F
        if s == 0:
            rom[p + 4] = (rom[p + 4] & 0x0F) | (hi_nibble << 4)
        elif s == 1:
            rom[p + 4] = (rom[p + 4] & 0xF0) | hi_nibble
        elif s == 2:
            rom[p + 5] = (rom[p + 5] & 0x0F) | (hi_nibble << 4)
        else:
            rom[p + 5] = (rom[p + 5] & 0xF0) | hi_nibble


def _stamp_8x8(grid: list[list[int]], local_char: int, px64: list[int] | tuple[int, ...]) -> None:
    cx = (local_char % 16) * 8
    cy = (local_char // 16) * 8
    for y in range(8):
        for x in range(8):
            grid[cy + y][cx + x] = px64[y * 8 + x] & 0x07


def _split_half16_to_8x8(rows16x8: tuple[str, ...]) -> tuple[list[int], list[int]]:
    top = [int(ch) for r in rows16x8[:8] for ch in r]
    bot = [int(ch) for r in rows16x8[8:] for ch in r]
    assert len(top) == 64 and len(bot) == 64
    return top, bot


def _quantize_totem_top_from_donor() -> tuple[list[int], list[int]] | None:
    """Extract carved Deku face totem cap from Swamp1.png (224,144) onto Row 4 HI if available."""
    if not REF_SWAMP1.exists():
        return None
    im = Image.open(REF_SWAMP1).crop((224, 144, 240, 160)).convert("RGB")
    px = im.load()
    rows: list[list[int]] = []
    for y in range(16):
        row = []
        for x in range(8):
            r, g, b = px[x, y]
            # Edge moss frame for x in {0,1} or cyan-magenta transparent background
            if x == 0 or (r > 190 and b > 190) or (g > 190 and b > 150) or (r == 216 and g == 176 and b == 216):
                row.append(7 if (x + y) % 2 == 0 else 5)
                continue
            lum = (r * 3 + g * 6 + b) / 10.0
            if lum < 52:
                row.append(1)
            elif g >= r - 4 and g > b + 14:
                row.append(7 if lum < 96 else (5 if lum < 142 else 6))
            else:
                row.append(2 if lum < 92 else (3 if lum < 145 else 4))
        rows.append(row)
    # Add lush leafy crest on top row so silhouette blends naturally on grass & court tops
    rows[0] = [7, 7, 1, 1, 1, 1, 1, 1]
    rows[1] = [5, 7, 1, 6, 5, 6, 5, 1]
    top = [v for r in rows[:8] for v in r]
    bot = [v for r in rows[8:] for v in r]
    return top, bot


def _build_deku_village_grid(ctx: cos.OverworldContext) -> list[list[int]]:
    """Build the full 64x32 lived-in Deku Village layout on wide SW $A8/$A9.

    Preserves:
      - West entry seam OW $2F (x=31) <-> SW $A8 (x=0..4, y=13..15)
      - North cliff border (y=0..3) against SW $A0/$A1
      - East cliff border (gx=62..63) against SW $AA ocean
      - South Goron Coast pass at gx=44..47, y=29..31 ($A9 lx=12..15)
      - OW $2E / OW $2F remain 100% untouched.

    Fixes:
      - SEAM-001 south seam mismatches on y=31 against SW $B0/$B1
      - CURV-002 flat 26-tile straight wall along y=29
      - PROP-001 isolated 1-tile bushes on $A8
    """
    _, _, base_grid = ctx.area_grid(0xA8)
    g = [list(row) for row in base_grid]

    def fill(x0: int, y0: int, x1: int, y1: int, tid: int) -> None:
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                g[y][x] = tid

    def draw_hummock(x0: int, y0: int, x1: int, y1: int, interior_tid: int = 0x0152) -> None:
        """Stamp an organic bank-framed swamp hummock island using authentic $2E/$2F/$A8 tiles."""
        # Row y0: north water lip
        g[y0][x0] = 0x0A5B
        if x1 - x0 >= 3:
            g[y0][x0 + 1] = 0x0A5C
            for x in range(x0 + 2, x1):
                g[y0][x] = 0x0A5D
        else:
            for x in range(x0 + 1, x1):
                g[y0][x] = 0x0A5D
        g[y0][x1] = 0x0A5E

        # Row y0+1: north turf lip
        g[y0 + 1][x0] = 0x0A63
        if x1 - x0 >= 3:
            g[y0 + 1][x0 + 1] = 0x0A64
            for x in range(x0 + 2, x1):
                g[y0 + 1][x] = 0x0A65
        else:
            for x in range(x0 + 1, x1):
                g[y0 + 1][x] = 0x0A65
        g[y0 + 1][x1] = 0x0A66

        # Middle rows
        for idx, y in enumerate(range(y0 + 2, y1)):
            g[y][x0] = 0x0A52 if idx == 0 else (0x0A5A if idx % 2 == 1 else 0x0A62)
            for x in range(x0 + 1, x1):
                g[y][x] = interior_tid
            g[y][x1] = 0x0A50 if idx == 0 else (0x0A58 if idx % 2 == 1 else 0x0A60)

        # Row y1: south water lip
        g[y1][x0] = 0x0A54
        if x1 - x0 >= 3:
            g[y1][x0 + 1] = 0x0A55
            for x in range(x0 + 2, x1 - 1):
                g[y1][x] = 0x0A56
            g[y1][x1 - 1] = 0x0A57
        else:
            for x in range(x0 + 1, x1):
                g[y1][x] = 0x0A56
        g[y1][x1] = 0x0A53

    def draw_bridge_h(x0: int, x1: int, y_top: int, deck_rows: int = 2) -> None:
        """Draw a framed horizontal wooden boardwalk with lotus bollards at both ends."""
        y_bot = y_top + deck_rows + 1
        g[y_top][x0] = 0x0A77
        g[y_top][x1] = 0x0A77
        g[y_bot][x0] = 0x0A77
        g[y_bot][x1] = 0x0A77
        for x in range(x0 + 1, x1):
            g[y_top][x] = 0x0A4B
            g[y_bot][x] = 0x0A43
        for y in range(y_top + 1, y_bot):
            g[y][x0] = 0x0AA3
            g[y][x1] = 0x0AA3
            for x in range(x0 + 1, x1):
                g[y][x] = 0x0A4A

    # 1. Start with clean outer swamp meadow/earth & central open mire basin
    fill(4, 4, 43, 28, 0x0034)   # Lush swamp grass on west & south-west
    fill(44, 4, 60, 28, 0x0152)  # Warm earth terrace on east & south-east approach
    # Carve organic stepped mire basin (x=9..56, y=4..25)
    fill(10, 5, 55, 24, 0x0A45)
    # Outer mire borders: North (y=4), South (y=25), West (x=9), East (x=56)
    g[4][9] = 0x0A4D
    for x in range(10, 56):
        g[4][x] = 0x0A4E
    g[4][56] = 0x0A4F
    for y in range(5, 25):
        g[y][9] = 0x0A44
        g[y][56] = 0x0A46
    g[25][9] = 0x0A73
    for x in range(10, 56):
        g[25][x] = 0x0A48
    g[25][56] = 0x0A49

    # Organic stepped indentations on mire outer corners (breaks rectangular boxiness!)
    # NW meadow peninsula jutting into mire (x=9..12, y=4..7)
    fill(9, 4, 11, 6, 0x0034)
    g[4][12] = 0x0A4D
    g[5][12] = 0x0A44
    g[6][12] = 0x0A44
    g[7][9] = 0x0A4D
    g[7][10] = 0x0A4E
    g[7][11] = 0x0A4E
    g[7][12] = 0x0A53
    # SW lily-cove shore dressing along clean continuous west/south mire rim (x=9, y=22..25)
    g[22][10] = 0x0A75
    g[23][10] = 0x0A74
    g[24][10] = 0x0A59
    g[24][11] = 0x0A75

    # SE shallow wading lily-pad bay directly south of Royal Throne Court (gx=40..44, gy=24..25)
    # Keeps Pad 4 (42,20)->(42,25) hover corridor 100% clear of 0x01/0x02 walls!
    g[25][39] = 0x0A49
    for x in range(40, 45):
        g[24][x] = 0x0A6A if x % 2 == 0 else 0x0A6E
        g[25][x] = 0x0A6A if x != 42 else 0x0A75
    g[25][45] = 0x0A73

    # 2. West Gate Arrival Plaza (gx=4..8, gy=12..17) — preserves gx=0..4, y=13..15 seam!
    fill(4, 12, 8, 17, 0x0AA3)
    for x, y in ((5, 13), (6, 14), (7, 15), (5, 16), (8, 14)):
        g[y][x] = 0x0AAD
    g[12][4] = 0x0A77
    g[17][4] = 0x0A77
    g[12][5] = 0x0034
    g[17][5] = 0x0034
    g[12][7] = 0x09D9  # West Gate Carved Deku Totem Top
    g[13][7] = 0x09DA  # West Gate Carved Deku Totem Base
    g[14][7] = 0x0AA3  # West Gate Scout (7,14) stands on clean 0x0AA3!
    g[16][6] = 0x09DD
    g[16][7] = 0x09DD

    # 3. District 1 — Market Hummock (gx=14..23, gy=12..21)
    draw_hummock(14, 12, 23, 21, 0x0152)
    fill(15, 14, 22, 19, 0x0AA3)
    for x, y in ((16, 14), (19, 14), (21, 15), (16, 17), (20, 18), (22, 16), (18, 19)):
        g[y][x] = 0x0AAD
    # Carved stepping flagstones & Market Stall props (keep north bank row y=13 unbroken!)
    g[14][17] = 0x09DD
    g[14][18] = 0x0AA3  # Deku Flower Pad 1 (18,14) strictly on 0x0AA3 walkable!
    g[14][19] = 0x09DD
    g[15][17] = 0x0AA3  # Friendly Merchant Scrub (17,15) on 0x0AA3!
    g[15][18] = 0x09DE  # Merchant's Carved Stump Stall Counter!
    g[15][19] = 0x09DD
    g[18][20] = 0x0AAD  # Village Citizen #1 (20,18) on 0x0AAD!
    g[19][16] = 0x0A77  # SW Hummock Lotus Lantern
    g[19][22] = 0x0A77  # SE Hummock Lotus Lantern
    g[14][22] = 0x09DE  # Mossy Stump landmark
    # West Boardwalk: West Gate (8) -> Market Hummock (14), deck at gy=14..15
    draw_bridge_h(8, 14, 13, deck_rows=2)

    # 4. Hover-Only Trial Islet 1 — NW Canopy Islet (gx=16..22, gy=6..10)
    draw_hummock(16, 6, 22, 10, 0x0AA3)
    for x in range(17, 22):
        g[7][x] = 0x0AAD if x % 2 == 0 else 0x0AA3
    g[8][17] = 0x09DD
    g[8][18] = 0x0AA3  # Hover landing from Pad 1 (18,13 -> 18,8)
    g[8][19] = 0x09DD
    g[8][20] = 0x09DD
    g[8][21] = 0x0AA3  # Deku Flower Pad 2 (21,8) strictly on 0x0AA3!
    g[9][17] = 0x0A77  # Lotus lantern
    g[9][21] = 0x0A77
    g[7][17] = 0x09D9  # Islet Carved Deku Totem Top
    g[8][17] = 0x09DA  # Islet Carved Deku Totem Base
    # Keep east rim (22,8) hover-clean (0x0A58 has tt=0000)
    g[8][22] = 0x0A58

    # 5. Hover-Only Trial Islet 2 — Mid-Lagoon Lily Perch (gx=28..32, gy=6..10)
    draw_hummock(28, 6, 32, 10, 0x0AA3)
    g[8][29] = 0x09DD  # Hover landing from Pad 2 (21,8 -> 29,8)
    g[8][30] = 0x0AA3  # Deku Flower Pad 3 (30,8) strictly on 0x0AA3!
    g[8][31] = 0x09DD
    g[9][29] = 0x0A77
    g[9][31] = 0x0A77
    g[8][28] = 0x0A5A  # West rim hover-clean (tt=0000)
    g[8][32] = 0x0A58  # East rim hover-clean (tt=0000)

    # 6. District 3 — Royal Deku Pavilion / Throne Court ($A9 gx=35..49, gy=12..21)
    draw_hummock(35, 12, 49, 21, 0x0AA3)
    # North Royal Backdrop (gy=14)
    g[14][36] = 0x0152
    g[14][37] = 0x0A77
    g[14][38] = 0x09DD
    g[14][39] = 0x09D9  # Twin Carved Deku Royal Totem Left Top
    g[14][40] = 0x0A9C  # Ornate purple royal frame L
    g[14][41] = 0x0AA0  # Royal purple woven carpet
    g[14][42] = 0x0AF2  # Carved Stone Swamp/Deku Idol behind Throne!
    g[14][43] = 0x0AA0  # Royal purple woven carpet
    g[14][44] = 0x0A9A  # Ornate purple royal frame R
    g[14][45] = 0x09D9  # Twin Carved Deku Royal Totem Right Top
    g[14][46] = 0x09DD
    g[14][47] = 0x0A77
    g[14][48] = 0x0152
    # Throne Upper Dais (gy=15)
    g[15][37] = 0x09DD
    g[15][39] = 0x09DA  # Twin Carved Deku Royal Totem Left Base
    g[15][40] = 0x0A9C
    g[15][41] = 0x0AA0
    g[15][42] = 0x0AA0
    g[15][43] = 0x0AA0
    g[15][44] = 0x0A9A
    g[15][45] = 0x09DA  # Twin Carved Deku Royal Totem Right Base
    g[15][47] = 0x09DD
    # King's Throne Floor (gy=16) — MM Deku King stands at (42,16) on 0x0AA0!
    g[16][37] = 0x09DD
    g[16][40] = 0x0AA0
    g[16][41] = 0x0AA0
    g[16][42] = 0x0AA0  # MM Deku King (42,16)
    g[16][43] = 0x0AA0
    g[16][44] = 0x0AA0
    g[16][47] = 0x09DD
    # Royal Balustrade Wings + 3-tile Mossy Stone Stairs (gy=17..18)
    g[17][38], g[17][39], g[17][40] = 0x0AA5, 0x0AA6, 0x0AA7
    g[17][41], g[17][42], g[17][43] = 0x0AA4, 0x0AF6, 0x0AF6
    g[17][44], g[17][45], g[17][46] = 0x0AA5, 0x0AA6, 0x0AA7
    g[18][38], g[18][39], g[18][40] = 0x0AA8, 0x0AA9, 0x0AAA
    g[18][41], g[18][42], g[18][43] = 0x0AA4, 0x0AF6, 0x0AF6
    g[18][44], g[18][45], g[18][46] = 0x0AA8, 0x0AA9, 0x0AAA
    # Generous 3-tile side promenades (gx=36..37 and gx=47..48)
    for y in (17, 18):
        g[y][36] = 0x0AA3
        g[y][37] = 0x0AAD
        g[y][47] = 0x0AAD
        g[y][48] = 0x0AA3
    # Royal Forecourt (gy=19..20) — Butler (38,19), Princess (46,19), Flower Pad 4 (42,20)!
    g[19][36] = 0x0152
    g[19][37] = 0x09DD
    g[19][38] = 0x0AA3  # Village Deku Butler (38,19)
    g[19][39] = 0x0AAD
    g[19][40] = 0x09DD
    g[19][41] = 0x0AA3
    g[19][42] = 0x09DD
    g[19][43] = 0x0AA3
    g[19][44] = 0x09DD
    g[19][45] = 0x0AAD
    g[19][46] = 0x0AA3  # Village Deku Princess (46,19)
    g[19][47] = 0x09DD
    g[19][48] = 0x0152
    g[20][36] = 0x0152
    g[20][37] = 0x0A77
    g[20][38] = 0x0AA3
    g[20][39] = 0x0AAD
    g[20][40] = 0x09DD
    g[20][41] = 0x09DD
    g[20][42] = 0x0AA3  # Deku Flower Pad 4 (42,20) strictly on 0x0AA3!
    g[20][43] = 0x09DD
    g[20][44] = 0x09DD
    g[20][45] = 0x0AAD
    g[20][46] = 0x0AA3
    g[20][47] = 0x0A77
    g[20][48] = 0x0152

    # Central Boardwalk: Market Hummock (23) -> Royal Pavilion (35), deck at gy=16..17
    draw_bridge_h(23, 35, 15, deck_rows=2)
    # East Boardwalk: Royal Pavilion (49) -> East Terrace (56), deck at gy=16..17
    draw_bridge_h(49, 56, 15, deck_rows=2)

    # 7. District 4 — Butler's Canopy Perch ($A9 gx=36..49, gy=5..10)
    draw_hummock(36, 5, 49, 10, 0x0AA3)
    g[8][36] = 0x0A5A  # West rim hover-clean (tt=0000) for Pad 3 (30,8 -> 38,8)!
    for x in range(37, 49):
        g[7][x] = 0x0AAD if x % 2 == 0 else 0x0AA3
    # Royal finish carpet strip + Twin Totems framing Canopy Perch Goal Steward (42,8)!
    g[7][40] = 0x09D9  # Canopy Totem L Top
    g[8][40] = 0x09DA  # Canopy Totem L Base
    g[7][44] = 0x09D9  # Canopy Totem R Top
    g[8][44] = 0x09DA  # Canopy Totem R Base
    g[8][37] = 0x09DD
    g[8][38] = 0x0AA3  # Hover landing zone (38,8)
    g[8][39] = 0x09DD
    g[7][41], g[7][42], g[7][43] = 0x0AA0, 0x0AA0, 0x0AA0
    g[8][41], g[8][42], g[8][43] = 0x0AA0, 0x0AA0, 0x0AA0  # Goal Steward at (42,8)!
    g[8][45] = 0x09DD
    g[8][46] = 0x0AAD
    g[9][38] = 0x0A77
    g[9][46] = 0x0A77
    # NE Return Boardwalk: Butler Perch (49) -> East Terrace (56), deck at gy=7..8
    draw_bridge_h(49, 56, 6, deck_rows=2)

    # 8. East Bank Stepping Promenade & South Goron-Pass Plaza (gx=40..59, gy=6..28)
    for y in range(7, 28):
        if y not in (6, 9, 15, 18):
            g[y][57] = 0x0AA3 if y % 2 == 0 else 0x0AAD
            g[y][58] = 0x09DD if y % 3 == 0 else 0x0152
    # East Terrace scenic fern/stump rim along east cliff (gx=59..60)
    for x, y, tid in (
        (59, 6, 0x09DB), (60, 7, 0x09DB), (59, 11, 0x09DE), (60, 12, 0x09DC),
        (59, 13, 0x09DC), (59, 20, 0x09DB), (60, 21, 0x09DB), (59, 24, 0x09DE),
        (60, 25, 0x09DC), (59, 26, 0x09DC),
    ):
        g[y][x] = tid

    # South Goron-Pass Promenade (gx=40..57, gy=26..28) connecting East Terrace & Pad 4 landing -> Pass (44..47)
    for x in range(41, 57):
        g[26][x] = 0x0AA3 if x % 2 == 0 else 0x0AAD
        g[27][x] = 0x09DD if x in (41, 43, 47, 50, 53) else 0x0AA3
    g[26][40] = 0x0A77
    g[26][48] = 0x0A77
    g[27][45] = 0x0AA3  # Citizen #3 Goron Pass Guide (45,27) on 0x0AA3!
    # Clean paved throat right into South Goron Pass (gx=44..47, gy=28..30)
    for x in range(44, 48):
        g[28][x] = 0x0AA3 if x in (45, 46) else 0x0152
        g[29][x] = 0x0152
        g[30][x] = 0x0152
        g[31][x] = 0x0152

    # 9. Lush West & South-West Meadow Dressing (clustered — ZERO lonely 1-tile bushes!)
    # NW fern & stump grove (gx=5..8, gy=5..10)
    for x, y, tid in (
        (5, 5, 0x09DB), (6, 5, 0x09DB), (5, 6, 0x09DC), (6, 6, 0x09DC),
        (7, 6, 0x09DE), (5, 8, 0x09DC), (6, 8, 0x09DB), (7, 8, 0x09DC),
        (5, 9, 0x09DC), (6, 9, 0x09DE), (9, 5, 0x09DC), (10, 5, 0x09DB),
    ):
        g[y][x] = tid
    # SW Lily Meadow Overlook around Citizen #2 (8,25)
    for x, y, tid in (
        (5, 19, 0x09DB), (6, 19, 0x09DB), (5, 20, 0x09DC), (6, 20, 0x09DC),
        (5, 23, 0x09DE), (6, 23, 0x09DC), (5, 24, 0x09DC),
        (7, 25, 0x09DD), (8, 25, 0x0034), (9, 25, 0x09DD),  # Citizen #2 at (8,25)!
        (11, 24, 0x09DC), (12, 24, 0x09DC),
        (15, 26, 0x09DC), (16, 26, 0x09DB), (17, 26, 0x09DC),
        (22, 27, 0x09DC), (23, 27, 0x09DE), (24, 27, 0x09DC),
        (30, 26, 0x09DC), (31, 26, 0x09DB), (32, 26, 0x09DC),
        (36, 27, 0x09DC), (37, 27, 0x09DC),
    ):
        g[y][x] = tid

    # 10. Organic Mire Water Life: Lily Pads (A75), Cattails (A74), Shoals (A59/A6E/A6A)
    # Shallow teal lagoon shoal under River Zora Swimmer (26,11) -> 100% swimmable/walkable ground!
    g[11][25] = 0x0A59
    g[11][26] = 0x0A6A  # River Zora Swimmer (26,11) on walkable/swimmable shallow lagoon!
    g[11][27] = 0x0A6E
    for x, y, tid in (
        (13, 9, 0x0A75), (14, 9, 0x0A74), (11, 10, 0x0A59), (12, 11, 0x0A75),
        (24, 7, 0x0A75), (25, 8, 0x0A59), (26, 8, 0x0A75), (25, 10, 0x0A75),
        (27, 12, 0x0A75), (25, 13, 0x0A74), (29, 13, 0x0A59), (32, 12, 0x0A75),
        (34, 8, 0x0A75), (34, 9, 0x0A59), (33, 7, 0x0A74),
        (14, 23, 0x0A74), (15, 23, 0x0A75), (17, 23, 0x0A59), (20, 23, 0x0A75),
        (25, 20, 0x0A74), (26, 21, 0x0A75), (28, 22, 0x0A6E), (31, 21, 0x0A75),
        (33, 23, 0x0A74), (37, 23, 0x0A75), (46, 23, 0x0A75), (48, 23, 0x0A74),
        (52, 12, 0x0A75), (53, 13, 0x0A59), (52, 21, 0x0A74), (53, 22, 0x0A75),
    ):
        if g[y][x] == 0x0A45:
            g[y][x] = tid

    # 11. Seamless South Cliff Border with Mossy Viewing Overlook (eliminates CURV-002 cleanly!)
    for x in range(4, 43):
        g[29][x] = 0x01C2
        g[30][x] = 0x011C
    # Central South Mossy Overlook Patio (gx=19..26) smoothly transitions cliff lip 0x1C2 <-> 0x303
    for x in range(19, 27):
        g[27][x] = 0x0AA3 if x % 2 == 0 else 0x09DD
        g[28][x] = 0x0AAD if x % 2 == 0 else 0x0AA3
        g[29][x] = 0x0303
    g[27][19] = 0x0A77
    g[27][26] = 0x0A77
    g[29][43] = 0x0218
    g[30][43] = 0x02AB
    g[31][43] = 0x0539
    g[29][48] = 0x0304
    g[30][48] = 0x053E
    g[31][48] = 0x053E

    # 12. Fix ALL 4 SEAM-001 walkable_into_solid errors on y=31 <-> SW $B0/$B1 (y=0)!
    # Locked seam contract with @goron-overworld (#17):
    #   gx=0..22:  0x0152 (matches $B0 west ridge)
    #   gx=23..27: 0x0158 (solid cliff matching $B0 lava/cliff)
    #   gx=28:     0x0152
    #   gx=29..34: 0x0158 (solid cliff matching $B0/$B1 north cliff wall)
    #   gx=35..42: 0x0152
    #   gx=43:     0x0539 (west throat of Goron Coast Pass)
    #   gx=44..47: 0x0152 (OPEN Goron Coast Pass matching $B1 0x09C1!)
    #   gx=48:     0x053E (east throat of Goron Coast Pass)
    #   gx=49..52: 0x0152
    #   gx=53..63: 0x0158 (solid cliff matching $B1 east lava/cliff)
    for x in list(range(23, 28)) + list(range(29, 35)) + list(range(53, 64)):
        g[31][x] = 0x0158

    return g


def _curate_placements(ctx: cos.OverworldContext) -> tuple[list[tuple[int, int, int, int, int]], list[dict]]:
    """Compute exact (map_id, lx, ly, before_tid, after_tid) writes & staged sprite ops."""
    tile_writes: list[tuple[int, int, int, int, int]] = []
    before_a8 = ctx.screen_grid(0xA8)
    before_a9 = ctx.screen_grid(0xA9)
    new_wide = _build_deku_village_grid(ctx)

    for ly in range(32):
        for lx in range(32):
            if new_wide[ly][lx] != before_a8[ly][lx]:
                tile_writes.append((0xA8, lx, ly, before_a8[ly][lx], new_wide[ly][lx]))
            if new_wide[ly][32 + lx] != before_a9[ly][lx]:
                tile_writes.append((0xA9, lx, ly, before_a9[ly][lx], new_wide[ly][32 + lx]))

    # Tail Palace maps (OW $2E / OW $2F) remain 100% untouched.
    # Full 15-sprite lived-in Deku Village roster on Wide SW $A8/$A9 (mirrored p1 Day + p2 Night),
    # plus 2 objective OW $2D Phase 2 solid-statue embedding fixes (zero terrain edits on $2D).
    sprite_ops = [
        # Clear legacy broken/misplaced SW $A8 Phase 1 sprites (including bank-embedded (18,21))
        {"action": "clear_screen", "screen": 0xA8, "phases": (1, 2), "label": "Reset SW $A8/$A9 p1/p2 to verified Deku Village roster"},
        # Royal Deku Pavilion ($A9 Throne Court)
        {"action": "add", "screen": 0xA8, "x": 42, "y": 16, "sid": 0xA0, "phases": (1, 2), "label": "MM Deku King ($A0 sub $03, Throne Dais 42,16)"},
        {"action": "add", "screen": 0xA8, "x": 38, "y": 19, "sid": 0xA0, "phases": (1, 2), "label": "Village Deku Butler ($A0 sub $04, Glide Trial Host 38,19)"},
        {"action": "add", "screen": 0xA8, "x": 46, "y": 19, "sid": 0xA0, "phases": (1, 2), "label": "Village Deku Princess ($A0 sub $05, Forecourt East 46,19)"},
        # Village Citizens, Merchant & Scouts ($A0 sub $06-$08, Mask-Form Aware!)
        {"action": "add", "screen": 0xA8, "x": 17, "y": 15, "sid": 0xA0, "phases": (1, 2), "label": "Friendly Deku Merchant Scrub ($A0 sub $07, Market Stall 17,15)"},
        {"action": "add", "screen": 0xA8, "x": 20, "y": 18, "sid": 0xA0, "phases": (1, 2), "label": "Deku Village Citizen #1 ($A0 sub $06, Market Hummock 20,18)"},
        {"action": "add", "screen": 0xA8, "x": 8,  "y": 25, "sid": 0xA0, "phases": (1, 2), "label": "Deku Village Citizen #2 ($A0 sub $06, SW Lily Meadow 8,25)"},
        {"action": "add", "screen": 0xA8, "x": 45, "y": 27, "sid": 0xA0, "phases": (1, 2), "label": "Deku Village Citizen #3 ($A0 sub $06, South Goron Pass Guide 45,27)"},
        {"action": "add", "screen": 0xA8, "x": 7,  "y": 14, "sid": 0xA0, "phases": (1, 2), "label": "West Gate Deku Scout ($A0 sub $08, West Arrival Plaza 7,14)"},
        {"action": "add", "screen": 0xA8, "x": 42, "y": 8,  "sid": 0xA0, "phases": (1, 2), "label": "Canopy Glide Trial Goal Steward ($A0 sub $08, Butler Perch 42,8)"},
        # River Zora Diplomatic Envoys ($34 sub $00-$01, Slot 1 SP-6)
        {"action": "add", "screen": 0xA8, "x": 28, "y": 16, "sid": 0x34, "phases": (1, 2), "label": "River Zora Envoy Walker ($34 sub $00, Central Boardwalk 28,16)"},
        {"action": "add", "screen": 0xA8, "x": 26, "y": 11, "sid": 0x34, "phases": (1, 2), "label": "River Zora Lagoon Swimmer ($34 sub $01, North Lagoon 26,11)"},
        # 4 Chained Deku Flower Launch Pads ($77, strictly on 0x0AA3 walkable plinths!)
        {"action": "add", "screen": 0xA8, "x": 18, "y": 14, "sid": 0x77, "phases": (1, 2), "label": "Deku Flower Pad 1 (Market Hummock N -> NW Islet, 96px N)"},
        {"action": "add", "screen": 0xA8, "x": 21, "y": 8,  "sid": 0x77, "phases": (1, 2), "label": "Deku Flower Pad 2 (NW Canopy Islet -> Mid-Lagoon Perch, 96px E)"},
        {"action": "add", "screen": 0xA8, "x": 30, "y": 8,  "sid": 0x77, "phases": (1, 2), "label": "Deku Flower Pad 3 (Mid-Lagoon Perch -> Butler Perch, 96px E)"},
        {"action": "add", "screen": 0xA8, "x": 42, "y": 20, "sid": 0x77, "phases": (1, 2), "label": "Deku Flower Pad 4 (Royal Throne Court S -> South Promenade, 64px S)"},
        # Objective OW $2D Phase 2 solid-statue embedding fixes (zero terrain edits on $2D)
        {"action": "move_match", "screen": 0x2D, "phase": 2, "sid": 0xA0, "from_x": 21, "from_y": 3, "to_x": 23, "to_y": 3, "label": "Fix OW $2D p2 Withering Scrub embedded in left statue 0x681"},
        {"action": "move_match", "screen": 0x2D, "phase": 2, "sid": 0x14, "from_x": 13, "from_y": 20, "to_x": 14, "to_y": 19, "label": "Fix OW $2D p2 Business Scrub embedded in left statue 0x687"},
    ]
    return tile_writes, sprite_ops


def _bfs_reachable(grid: list[list[int]], ctx: cos.OverworldContext, map_id: int, start: tuple[int, int]) -> set[tuple[int, int]]:
    h, w = len(grid), len(grid[0])
    walkable = {0x00, 0x05, 0x06, 0x07, 0x09, 0x0E, 0x0F, 0x14, 0x15, 0x16, 0x17, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x40, 0x48, 0x4A}

    def can_walk(x: int, y: int) -> bool:
        tid = grid[y][x]
        words = ctx.tile16_words(map_id, tid)
        return any(ctx.ow_tt[qw & 0x1FF] in walkable for qw in words if (qw & 0x1FF) < len(ctx.ow_tt))

    if not can_walk(*start):
        return set()
    seen = {start}
    q = deque([start])
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen and can_walk(nx, ny):
                seen.add((nx, ny))
                q.append((nx, ny))
    return seen


def run_proposal(
    src_rom_path: Path,
    *,
    work_rom_path: Path | None = None,
    mode: str = "dry-run",
    render_dir: Path | None = None,
) -> dict:
    if mode not in ("dry-run", "apply"):
        raise ValueError(f"Unsupported mode: {mode}")

    src_bytes = bytearray(src_rom_path.read_bytes())
    src_sha = hashlib.sha256(src_bytes).hexdigest()

    # 1. Verify ASM-unowned Bank $5C high tail empty & Tile16 IDs unpinned + unused globally
    nonzero_pack = sum(1 for b in src_bytes[SHEET_2B_PACK_PC_START:SHEET_2B_PACK_PC_END] if b not in (0x00, 0xFF))
    if nonzero_pack != 0:
        raise RuntimeError(
            f"Bank $5C pack window 0x{SHEET_2B_PACK_PC_START:06X}..0x{SHEET_2B_PACK_PC_END:06X} "
            f"not empty ({nonzero_pack} non-empty bytes)"
        )

    ctx = cos.OverworldContext(bytes(src_bytes), ROOT)
    used_chrs_in_4 = set()
    for m in SHEET_2B_SHARED_MAPS:
        for row in ctx.screen_grid(m):
            for tid in row:
                for q in ctx.tile16_words(m, tid):
                    used_chrs_in_4.add(q & 0x3FF)

    for cname, loc in RESERVED_2B_CHARS.items():
        if (0x100 + loc) in used_chrs_in_4:
            raise RuntimeError(f"Sheet $2B slot 0x{loc:02X} ({cname}) is not free in target maps!")

    # Load tile16_pins.json check
    pins_path = ROOT / "Scripts/Build/tile16_pins.json"
    pinned_t16: set[int] = set()
    if pins_path.exists():
        pdoc = json.loads(pins_path.read_text())

        def _collect(obj: object) -> None:
            if isinstance(obj, int):
                pinned_t16.add(obj)
            elif isinstance(obj, str) and obj.startswith("0x"):
                try:
                    pinned_t16.add(int(obj, 16))
                except ValueError:
                    pass
            elif isinstance(obj, list):
                for x in obj:
                    _collect(x)
            elif isinstance(obj, dict):
                for v in obj.values():
                    _collect(v)

        _collect(pdoc)

    used_t16_global: set[int] = set()
    for m in range(ctx.capacity):
        for row in ctx.screen_grid(m):
            used_t16_global.update(row)
    for tid in NEW_TILE16_IDS:
        if tid in pinned_t16 or tid in used_t16_global:
            raise RuntimeError(f"Candidate Tile16 0x{tid:04X} is already pinned or used!")

    # 2. Build modified Sheet $2B & new Tile16 entries
    raw_2b, _ = sheet_table.decomp(src_bytes, sheet_table.ptr(src_bytes, SHEET_2B_ID))
    grid_2b = sheet_codec.sheet_to_grid(raw_2b)

    tot_top_pair = _quantize_totem_top_from_donor() or _split_half16_to_8x8(FALLBACK_TOTEM_TOP_16X8LEFT)
    tot_bot_pair = _split_half16_to_8x8(FALLBACK_TOTEM_BOT_16X8LEFT)
    fern_pair = _split_half16_to_8x8(FALLBACK_FERN_BUSH_16X8LEFT)
    wild_pair = _split_half16_to_8x8(FALLBACK_WILD_TUFT_16X8LEFT)
    stump_pair = _split_half16_to_8x8(FALLBACK_MOSS_STUMP_16X8LEFT)
    flag_q = [int(ch) for r in FALLBACK_MOSS_FLAG_8X8 for ch in r]

    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["totem_top_tl"], tot_top_pair[0])
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["totem_top_bl"], tot_top_pair[1])
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["totem_bot_tl"], tot_bot_pair[0])
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["totem_bot_bl"], tot_bot_pair[1])
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["fern_bush_tl"], fern_pair[0])
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["fern_bush_bl"], fern_pair[1])
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["wild_tuft_tl"], wild_pair[0])
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["wild_tuft_bl"], wild_pair[1])
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["moss_flag_q"], flag_q)
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["moss_stump_tl"], stump_pair[0])
    _stamp_8x8(grid_2b, RESERVED_2B_CHARS["moss_stump_bl"], stump_pair[1])

    new_raw_2b = sheet_codec.grid_to_sheet(grid_2b)
    comp_2b = lz2.compress(new_raw_2b)
    dec_2b, used_len = lz2.decompress(comp_2b, 0)
    if dec_2b != new_raw_2b or used_len != len(comp_2b):
        raise RuntimeError("Sheet $2B LZ2 round-trip verification failed")

    def qword(local_char: int, pal_row: int, hflip: bool = False, vflip: bool = False) -> int:
        w = ((pal_row & 7) << 10) | ((0x100 + local_char) & 0x3FF)
        if hflip:
            w |= 0x4000
        if vflip:
            w |= 0x8000
        return w

    new_t16_defs: dict[int, tuple[int, int, int, int]] = {
        0x09D9: (
            qword(RESERVED_2B_CHARS["totem_top_tl"], 4, False),
            qword(RESERVED_2B_CHARS["totem_top_tl"], 4, True),
            qword(RESERVED_2B_CHARS["totem_top_bl"], 4, False),
            qword(RESERVED_2B_CHARS["totem_top_bl"], 4, True),
        ),
        0x09DA: (
            qword(RESERVED_2B_CHARS["totem_bot_tl"], 4, False),
            qword(RESERVED_2B_CHARS["totem_bot_tl"], 4, True),
            qword(RESERVED_2B_CHARS["totem_bot_bl"], 4, False),
            qword(RESERVED_2B_CHARS["totem_bot_bl"], 4, True),
        ),
        0x09DB: (
            qword(RESERVED_2B_CHARS["fern_bush_tl"], 4, False),
            qword(RESERVED_2B_CHARS["fern_bush_tl"], 4, True),
            qword(RESERVED_2B_CHARS["fern_bush_bl"], 4, False),
            qword(RESERVED_2B_CHARS["fern_bush_bl"], 4, True),
        ),
        0x09DC: (
            qword(RESERVED_2B_CHARS["wild_tuft_tl"], 3, False),
            qword(RESERVED_2B_CHARS["wild_tuft_tl"], 3, True),
            qword(RESERVED_2B_CHARS["wild_tuft_bl"], 3, False),
            qword(RESERVED_2B_CHARS["wild_tuft_bl"], 3, True),
        ),
        0x09DD: (
            qword(RESERVED_2B_CHARS["moss_flag_q"], 3, False, False),
            qword(RESERVED_2B_CHARS["moss_flag_q"], 3, True, False),
            qword(RESERVED_2B_CHARS["moss_flag_q"], 3, False, True),
            qword(RESERVED_2B_CHARS["moss_flag_q"], 3, True, True),
        ),
        0x09DE: (
            qword(RESERVED_2B_CHARS["moss_stump_tl"], 4, False),
            qword(RESERVED_2B_CHARS["moss_stump_tl"], 4, True),
            qword(RESERVED_2B_CHARS["moss_stump_bl"], 4, False),
            qword(RESERVED_2B_CHARS["moss_stump_bl"], 4, True),
        ),
    }

    tile_writes, sprite_ops = _curate_placements(ctx)

    summary = {
        "mode": mode,
        "source_rom": str(src_rom_path),
        "source_sha256": src_sha,
        "sheet_2b_pack_pc": f"0x{SHEET_2B_PACK_PC_START:06X}",
        "sheet_2b_pack_snes": f"${0x80 | (SHEET_2B_PACK_PC_START // 0x8000):02X}:{0x8000 | (SHEET_2B_PACK_PC_START & 0x7FFF):04X}",
        "sheet_2b_pack_bytes": len(comp_2b),
        "reserved_2b_chars": {k: f"0x{v:02X}" for k, v in RESERVED_2B_CHARS.items()},
        "new_tile16_ids": [f"0x{t:04X}" for t in NEW_TILE16_IDS],
        "tile_write_count": len(tile_writes),
        "sprite_op_count": len(sprite_ops),
        "tile_writes": [
            {
                "map": f"0x{m:02X}",
                "x": lx,
                "y": ly,
                "before": f"0x{bef:04X}",
                "after": f"0x{aft:04X}",
            }
            for (m, lx, ly, bef, aft) in tile_writes
        ],
        "sprite_ops": sprite_ops,
    }

    if mode == "dry-run":
        return summary

    if work_rom_path is None:
        raise ValueError("--work-dir is required in apply mode")
    _refuse_if_unsafe_target(work_rom_path)

    # 3. Apply Sheet $2B relocation into ASM-unowned Bank $5C high tail ($DC:F000) + new Tile16 entries
    rom = bytearray(src_bytes)
    raw_dir = bytes(rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE])
    revision = struct.unpack_from("<H", raw_dir, 8)[0] if raw_dir.startswith(lnl.MAGIC) else 0
    if revision == 5:
        capacity, tail_actor_bank, entries_map = lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)
    else:
        capacity, tail_actor_bank, entries_map = 160, 0x4C, None

    pack_cursor = SHEET_2B_PACK_PC_START
    if pack_cursor + len(comp_2b) > SHEET_2B_PACK_PC_END:
        raise RuntimeError(
            f"Sheet $2B compressed payload ({len(comp_2b)} B) exceeds Bank $5C high tail window"
        )
    rom[pack_cursor : pack_cursor + len(comp_2b)] = comp_2b
    snes_bank = 0x80 | (pack_cursor // 0x8000)
    snes_addr = 0x8000 | (pack_cursor & 0x7FFF)
    hi = (snes_addr >> 8) & 0xFF
    lo = snes_addr & 0xFF
    for tb, th, tl in (
        (sheet_table.pc(sheet_table.TBL_BANK), sheet_table.pc(sheet_table.TBL_HIGH), sheet_table.pc(sheet_table.TBL_LOW)),
        (sheet_table.pc(sheet_table.NEW_BANK), sheet_table.pc(sheet_table.NEW_HIGH), sheet_table.pc(sheet_table.NEW_LOW)),
    ):
        rom[tb + SHEET_2B_ID] = snes_bank
        rom[th + SHEET_2B_ID] = hi
        rom[tl + SHEET_2B_ID] = lo
    pack_cursor += (len(comp_2b) + 15) & ~15

    for tid, quads in new_t16_defs.items():
        off = sic.PC_MAP16_EXPANDED + tid * 8
        for qi, q in enumerate(quads):
            _write_u16(rom, off + qi * 2, q)

    # Split writes: >= 0xA0 (SW $A8/$A9) via native Map32 + Bank $5C sheet; < 0xA0 via z3ed overworld-set-tile
    tail_writes: dict[int, list[tuple[int, int, int]]] = {}
    base_writes: list[tuple[int, int, int, int, int]] = []
    for item in tile_writes:
        m_id, lx, ly, _bef, aft = item
        if m_id >= 0xA0:
            tail_writes.setdefault(m_id, []).append((lx, ly, aft))
        else:
            base_writes.append(item)

    if tail_writes:
        hi_base = ctx.native_tables["map32_high"]
        lo_base = ctx.native_tables["map32_low"]
        used_t32: set[int] = set()
        for m in range(ctx.capacity):
            p_hi = ctp.read_u24(rom, hi_base + m * 3) if m >= 0xA0 else ctp.read_u24(rom, ctp.MAP32_PTR_HI_PC + m * 3)
            p_lo = ctp.read_u24(rom, lo_base + m * 3) if m >= 0xA0 else ctp.read_u24(rom, ctp.MAP32_PTR_LO_PC + m * 3)
            if p_hi and p_lo:
                d_hi = ctp.lz2_decompress_ow(rom, ctp.snes_to_pc(p_hi), max_output=256)
                d_lo = ctp.lz2_decompress_ow(rom, ctp.snes_to_pc(p_lo), max_output=256)
                for idx in range(min(256, len(d_hi), len(d_lo))):
                    used_t32.add((d_hi[idx] << 8) | d_lo[idx])
        m32_table = list(ctx.map32_table)
        m32_lookup: dict[tuple[int, int, int, int], int] = {}
        for idx, q in enumerate(m32_table):
            m32_lookup.setdefault(q, idx)
        free_t32 = [idx for idx in range(len(m32_table)) if idx not in used_t32]
        # Store compressed Map32 planes inside trailing free pad of eid=212 (Bank $4A, $CA:xxxx),
        # spilling cleanly into the freed original $A8/$A9 Bank $49 ($C9:xxxx) region if needed,
        # so every OOSOW192 atlas-span invariant passes 100% in z3ed & Lyra directory CRC!
        atlas_pc = 0x257CB0
        if not all(b in (0x00, 0xFF) for b in rom[atlas_pc:0x258000]):
            raise RuntimeError("Bank $4A (eid=212) trailing atlas region is not free")
        orig_a89_pc = ctp.snes_to_pc(ctp.read_u24(rom, hi_base + 0xA8 * 3))
        orig_a89_end = orig_a89_pc + 520  # original $A8/$A9 hi+lo planes live contiguously in Bank $49

        for m_id, edits in sorted(tail_writes.items()):
            grid = [list(r) for r in ctx.screen_grid(m_id)]
            for lx, ly, aft in edits:
                grid[ly][lx] = aft
            hi_bytes = bytearray(256)
            lo_bytes = bytearray(256)
            for idx in range(256):
                tx0, ty0 = (idx & 15) * 2, (idx >> 4) * 2
                quad = (grid[ty0][tx0], grid[ty0][tx0 + 1], grid[ty0 + 1][tx0], grid[ty0 + 1][tx0 + 1])
                t32 = m32_lookup.get(quad)
                if t32 is None:
                    if not free_t32:
                        raise RuntimeError("Exhausted free Map32 slots")
                    t32 = free_t32.pop()
                    _set_map32_entry(rom, t32, quad)
                    m32_table[t32] = quad
                    m32_lookup[quad] = t32
                hi_bytes[idx] = (t32 >> 8) & 0xFF
                lo_bytes[idx] = t32 & 0xFF

            for tbl_base, raw_plane in ((hi_base, bytes(hi_bytes)), (lo_base, bytes(lo_bytes))):
                comp = _lz2_compress_ow(raw_plane)
                if ctp.lz2_decompress_ow(comp, 0, max_output=256) != raw_plane:
                    raise RuntimeError(f"Map 0x{m_id:02X} OW LZ2 round-trip verification failed")
                if atlas_pc + len(comp) <= 0x258000:
                    rom[atlas_pc : atlas_pc + len(comp)] = comp
                    snes_ptr = (0xCA << 16) | (0x8000 | (atlas_pc & 0x7FFF))
                    _write_u24(rom, tbl_base + m_id * 3, snes_ptr)
                    atlas_pc += len(comp)
                elif orig_a89_pc + len(comp) <= orig_a89_end:
                    rom[orig_a89_pc : orig_a89_pc + len(comp)] = comp
                    bank_byte = 0x80 | (orig_a89_pc // 0x8000)
                    snes_ptr = (bank_byte << 16) | (0x8000 | (orig_a89_pc & 0x7FFF))
                    _write_u24(rom, tbl_base + m_id * 3, snes_ptr)
                    orig_a89_pc += len(comp)
                else:
                    raise RuntimeError("Atlas storage exhausted storing SW $A8/$A9 planes")

    # Enforce SW $A8/$A9 Day/Night/Peace sprGfx=$0B (Sheet $A6 + $B8) & sprPal=$03 (Deku SP-5)
    for m_id in TARGET_MAPS:
        for gfx_key in ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2"):
            if gfx_key in ctx.native_tables:
                rom[ctx.native_tables[gfx_key] + m_id] = 0x0B
        for pal_key in ("special_sprite_palettes", "special_sprite_palettes_phase1", "special_sprite_palettes_phase2"):
            if pal_key in ctx.native_tables:
                rom[ctx.native_tables[pal_key] + m_id] = 0x03

    if entries_map is not None:
        dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
        new_dir = lnl._encode_native_directory(
            bytes(rom),
            dir_entries,
            tail_actor_bank=tail_actor_bank,
            capacity=capacity,
            revision=revision,
        )
        rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
        lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)

    work_rom_path.parent.mkdir(parents=True, exist_ok=True)
    work_rom_path.write_bytes(rom)

    z3ed = sic.find_z3ed_bin()
    if z3ed is None:
        raise RuntimeError("z3ed binary not found")

    # Flush <= 0x9F Tile16 edits via z3ed overworld-set-tile
    for map_id, lx, ly, _bef, aft in base_writes:
        parent, _sz = ctx.parent_and_size(map_id)
        gx = lx + (32 if (map_id - parent) % 8 == 1 else 0)
        gy = ly + (32 if (map_id - parent) // 8 == 1 else 0)
        proc = subprocess.run(
            [
                str(z3ed),
                "overworld-set-tile",
                f"--rom={work_rom_path}",
                f"--map=0x{parent:02X}",
                f"--x={gx}",
                f"--y={gy}",
                f"--tile=0x{aft:04X}",
                "--write",
                "--allow-lyra-layout-writes",
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"z3ed overworld-set-tile failed at 0x{parent:02X} ({gx},{gy}) -> 0x{aft:04X}:\n"
                f"{proc.stdout}\n{proc.stderr}"
            )

    def _list_sprites(screen_id: int, phase_id: int) -> list[dict]:
        lst = subprocess.run(
            [
                str(z3ed),
                "overworld-list-sprites",
                f"--rom={work_rom_path}",
                f"--screen=0x{screen_id:02X}",
                f"--phase={phase_id}",
                "--format=json",
            ],
            capture_output=True,
            text=True,
        )
        if lst.returncode == 0 and "{" in lst.stdout:
            doc = json.loads(lst.stdout[lst.stdout.index("{") :])
            return doc["Overworld Sprites"]["sprites"]
        return []

    # Flush staged sprite ops via z3ed (clear_screen, add, move_match)
    added_sprites = 0
    moved_sprites = 0
    removed_sprites = 0
    for op in sprite_ops:
        act = op["action"]
        screen = op["screen"]
        if act == "clear_screen":
            for phase in op["phases"]:
                cur = _list_sprites(screen, phase)
                # Remove from highest index downward so indices stay valid
                for idx in range(len(cur) - 1, -1, -1):
                    rm_proc = subprocess.run(
                        [
                            str(z3ed),
                            "overworld-remove-sprite",
                            f"--rom={work_rom_path}",
                            f"--screen=0x{screen:02X}",
                            f"--phase={phase}",
                            f"--index={idx}",
                            "--write",
                            "--format=json",
                        ],
                        capture_output=True,
                        text=True,
                    )
                    if rm_proc.returncode == 0:
                        removed_sprites += 1
        elif act == "move_match":
            phase = op["phase"]
            sid = op["sid"]
            fx, fy = op["from_x"], op["from_y"]
            tx, ty = op["to_x"], op["to_y"]
            cur = _list_sprites(screen, phase)
            for idx, s in enumerate(cur):
                if int(s["sprite_id"], 16) == sid and s["tile"].replace(" ", "") == f"({fx},{fy})":
                    mv_proc = subprocess.run(
                        [
                            str(z3ed),
                            "overworld-move-sprite",
                            f"--rom={work_rom_path}",
                            f"--screen=0x{screen:02X}",
                            f"--phase={phase}",
                            f"--index={idx}",
                            f"--x={tx}",
                            f"--y={ty}",
                            f"--expect-id=0x{sid:02X}",
                            "--write",
                            "--format=json",
                        ],
                        capture_output=True,
                        text=True,
                    )
                    if mv_proc.returncode != 0:
                        raise RuntimeError(f"z3ed overworld-move-sprite failed: {mv_proc.stdout}\n{mv_proc.stderr}")
                    moved_sprites += 1
                    break
        elif act == "add":
            tx, ty, sid = op["x"], op["y"], op["sid"]
            for phase in op["phases"]:
                cur_sprites = _list_sprites(screen, phase)
                if any(
                    s["map_id"].lower() == f"0x{screen:02x}"
                    and int(s["sprite_id"], 16) == sid
                    and s["tile"].replace(" ", "") == f"({tx},{ty})"
                    for s in cur_sprites
                ):
                    continue
                add_proc = subprocess.run(
                    [
                        str(z3ed),
                        "overworld-add-sprite",
                        f"--rom={work_rom_path}",
                        f"--screen=0x{screen:02X}",
                        f"--phase={phase}",
                        f"--id=0x{sid:02X}",
                        f"--x={tx}",
                        f"--y={ty}",
                        "--write",
                        "--format=json",
                    ],
                    capture_output=True,
                    text=True,
                )
                if add_proc.returncode != 0:
                    raise RuntimeError(
                        f"z3ed overworld-add-sprite failed at 0x{screen:02X} p{phase} ({tx},{ty}) 0x{sid:02X}:\n"
                        f"{add_proc.stdout}\n{add_proc.stderr}"
                    )
                added_sprites += 1

    # Verify BFS walkability post-apply on staged ROM across ALL main districts + entry/exit!
    post_rom = work_rom_path.read_bytes()
    post_ctx = cos.OverworldContext(post_rom, ROOT)
    _, _, post_a8 = post_ctx.area_grid(0xA8)
    reach_a8 = _bfs_reachable(post_a8, post_ctx, 0xA8, (4, 14))
    must_reach = {
        "West Gate Entry": (4, 14),
        "West Gate Scout": (7, 14),
        "Market Hummock Merchant": (17, 15),
        "Market Hummock Citizen": (20, 18),
        "SW Lily Meadow Citizen": (8, 25),
        "Central Boardwalk Envoy": (28, 16),
        "MM Deku King Dais": (42, 16),
        "Royal Forecourt Butler": (38, 19),
        "Royal Forecourt Princess": (46, 19),
        "Butler Canopy Perch Goal": (42, 8),
        "South Promenade Guide": (45, 27),
        "South Goron Coast Pass": (45, 30),
    }
    missing_reach = {k: pt for k, pt in must_reach.items() if pt not in reach_a8}
    if missing_reach:
        raise RuntimeError(f"BFS walkability broken from West Entry (4,14): missing {missing_reach}")

    # Verify Deku Flower pads & hover corridors (zero 0x01 walls, zero non-0x0153 0x02 blockers!)
    flower_pads = [(18, 14), (21, 8), (30, 8), (42, 20)]
    for fx, fy in flower_pads:
        if post_a8[fy][fx] != 0x0AA3:
            raise RuntimeError(f"Deku Flower pad ({fx},{fy}) is on 0x{post_a8[fy][fx]:04X}, expected 0x0AA3!")

    corridors = {
        "Pad1_N_to_NW_Islet": [(18, y) for y in range(8, 15)],
        "Pad2_E_to_Mid_Perch": [(x, 8) for x in range(21, 30)],
        "Pad3_E_to_Butler_Perch": [(x, 8) for x in range(30, 39)],
        "Pad4_S_to_South_Prom": [(42, y) for y in range(20, 26)],
    }
    corridor_report: dict[str, str] = {}
    for cname, pts in corridors.items():
        for cx, cy in pts:
            tid = post_a8[cy][cx]
            m_id = 0xA8 if cx < 32 else 0xA9
            for q in post_ctx.tile16_words(m_id, tid):
                ch = q & 0x3FF
                tt = post_ctx.ow_tt[ch] if ch < len(post_ctx.ow_tt) else 0x01
                if tt == 0x01 or (tt == 0x02 and ch != 0x0153):
                    raise RuntimeError(
                        f"Hover corridor {cname} blocked at ({cx},{cy}) tid=0x{tid:04X} chr=0x{ch:03X} tt=0x{tt:02X}"
                    )
        corridor_report[cname] = f"CLEAR ({len(pts)} tiles)"

    summary["work_rom"] = str(work_rom_path)
    summary["work_sha256"] = _sha256(work_rom_path)
    summary["added_sprites"] = added_sprites
    summary["removed_sprites"] = removed_sprites
    summary["moved_sprites"] = moved_sprites
    summary["bfs_a8_court_reachable"] = len(reach_a8)
    summary["hover_corridors"] = corridor_report

    if render_dir is not None:
        render_dir.mkdir(parents=True, exist_ok=True)
        rendered: list[str] = []
        for m in (0xA8, 0x2D):
            out_png = render_dir / f"map_{m:02X}_polished.png"
            subprocess.run(
                [
                    str(z3ed),
                    "overworld-render",
                    f"--rom={work_rom_path}",
                    f"--screen=0x{m:02X}",
                    f"--out={out_png}",
                    "--overlays=sprites",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            rendered.append(str(out_png))
            out_clean = render_dir / f"map_{m:02X}_clean.png"
            subprocess.run(
                [
                    str(z3ed),
                    "overworld-render",
                    f"--rom={work_rom_path}",
                    f"--screen=0x{m:02X}",
                    f"--out={out_clean}",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            rendered.append(str(out_clean))
        summary["rendered_maps"] = rendered

    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, default=DEFAULT_SOURCE_PROJ, help="Read-only source .yazeproj or .sfc ROM")
    ap.add_argument("--work-dir", type=Path, help="Isolated staging directory (required for apply/revert)")
    ap.add_argument("--mode", choices=("dry-run", "apply", "revert"), default="dry-run")
    ap.add_argument("--render", action="store_true", help="Render polished maps via z3ed overworld-render in apply mode")
    args = ap.parse_args(argv)

    src_rom = args.source / "rom" if args.source.is_dir() else args.source
    if not src_rom.exists():
        print(f"ERROR: Source ROM not found: {src_rom}", file=sys.stderr)
        return 1

    if args.mode == "revert":
        if not args.work_dir:
            print("ERROR: --work-dir is required for revert", file=sys.stderr)
            return 1
        _refuse_if_unsafe_target(args.work_dir)
        bak = args.work_dir / "rom.pre_lane_b.bak"
        dst = args.work_dir / "rom"
        if not bak.exists():
            print(f"ERROR: Backup not found: {bak}", file=sys.stderr)
            return 1
        shutil.copy2(bak, dst)
        print(json.dumps({"mode": "revert", "restored": str(dst), "sha256": _sha256(dst)}, indent=2))
        return 0

    work_rom: Path | None = None
    if args.mode == "apply":
        if not args.work_dir:
            print("ERROR: --work-dir is required for apply", file=sys.stderr)
            return 1
        _refuse_if_unsafe_target(args.work_dir)
        args.work_dir.mkdir(parents=True, exist_ok=True)
        work_rom = args.work_dir / "rom"
        bak = args.work_dir / "rom.pre_lane_b.bak"
        if not bak.exists():
            shutil.copy2(src_rom, bak)
        if not work_rom.exists():
            shutil.copy2(src_rom, work_rom)

    render_dir = (args.work_dir / "renders") if (args.mode == "apply" and args.render and args.work_dir) else None
    result = run_proposal(
        src_rom if args.mode == "dry-run" else (args.work_dir / "rom.pre_lane_b.bak"),
        work_rom_path=work_rom,
        mode=args.mode,
        render_dir=render_dir,
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
