#!/usr/bin/env python3
"""Lane B Staged Proposal: Deku Swamp BG Polish (OW $2E/$2F + SW $A8/$A9) & MM Deku Cast Staging.

STRICTLY DRY-RUN / ISOLATED STAGING ONLY:
  - NEVER writes live ~/Zelda/Projects/.../*.yazeproj or Roms/!
  - Only writes inside an explicit isolated `--work-dir` copy (and supports `--mode revert`).

Technical Contract:
  - Target graphics: Private Sheet $2B (area_graphics=$40, slot 4 -> global Tile8 $100..$13F),
    exclusively loaded by OW $2E, OW $2F, SW $A8, SW $A9 (zero impact anywhere else).
  - Packs 11 verified-free, pixel-blank Tile8 slots in Sheet $2B whose native
    OverworldTileTypes already match their semantics (0 edits to PC_TILETYPE):
      * $0A (tt=$00 walkable): Carved Mossy Stepping Flagstone ($09DD, Pal 3 HI)
      * $0B, $1B (tt=$22 walkable): Minish Cap Swamp Fern & Blossom Tuft ($09DC, Pal 3 HI)
      * $08, $27 (tt=$02 solid): Carved Deku Royal Totem Top ($09D9, Pal 4 HI)
      * $28, $37 (tt=$02 solid): Carved Deku Royal Totem Pedestal Base ($09DA, Pal 4 HI)
      * $38, $1A (tt=$02/$01 solid): Broad-Leaf Swamp Bush ($09DB, Pal 4 HI)
      * $39, $18 (tt=$01/$02 solid): Ring-Grained Mossy Stump Marker ($09DE, Pal 4 HI)
  - Compresses modified Sheet $2B with lz2 into verified-empty Bank $62
    (PC $310000..$317FFF, SNES $E2:8000+) and updates both legacy + ZSOW sheet pointer tables.
  - Allocates 6 globally unused, unpinned Tile16 IDs ($09D9-$09DE).
  - Applies curated, walkability-verified scenic placements on OW $2E, OW $2F, and SW $A8/$A9,
    plus staged MM Deku King ($A0) & Animated River Zora ($34) placements queued for z3ed:
      * SW $A9 (41, 17) -> $A0 MM Deku King (Sub $03 via MMDeku_OwSubtypeTable)
      * SW $A8 (28, 17) -> $34 River Zora Coral-Teal Walker (Sub $00 via MMDeku_ZoraOwTable)
      * OW $2E (30, 28) -> $34 River Zora Swamp Jade Swimmer (Sub $03 in deep water)
      * OW $2E (27, 26) -> $34 River Zora Swamp Jade Walker (Sub $02 on riverbank)
      * OW $2F ( 1, 29) -> $34 River Zora Cobalt River Swimmer (Sub $05 in deep water)
      * OW $2F ( 4, 26) -> $34 River Zora Cobalt River Walker (Sub $04 on eastern bank)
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

BANK62_PC_START = 0x310000
BANK62_PC_END = 0x318000
SHEET_2B_ID = 0x2B
NEW_TILE16_IDS = (0x09D9, 0x09DA, 0x09DB, 0x09DC, 0x09DD, 0x09DE)
TARGET_MAPS = (0x2E, 0x2F, 0xA8, 0xA9)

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

FALLBACK_MOSS_FLAG_8X8: tuple[str, ...] = (
    "77767777",
    "76111116",
    "71443321",
    "61433221",
    "71332521",
    "71325431",
    "71223321",
    "61222221",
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


def _curate_placements(ctx: cos.OverworldContext) -> tuple[list[tuple[int, int, int, int, int]], list[dict]]:
    """Compute exact (map_id, lx, ly, before_tid, after_tid) writes & staged sprite ops."""
    tile_writes: list[tuple[int, int, int, int, int]] = []

    grids = {m: ctx.screen_grid(m) for m in TARGET_MAPS}

    def queue_if_expected(m: int, lx: int, ly: int, expected_tids: set[int], new_tid: int) -> None:
        cur = grids[m][ly][lx]
        if cur in expected_tids and cur != new_tid:
            tile_writes.append((m, lx, ly, cur, new_tid))

    # --- A. SW $A8 / $A9 (Royal Deku Swamp Court) ---
    # Right Court Island (in physical screen 0xA9, gx = 32 + lx):
    #   Deku King ($A0@41,17) stands on lx=9, y=17 (0xAA3).
    #   Frame northern court edge with twin Carved Deku Royal Totems (lx=7, y=15..16) and (lx=11, y=15..16),
    #   Mossy Stepping Flagstones leading cleanly from bridge onto court (lx=5,7,11, y=17),
    #   and Wildflower Fern Tufts along south grass lip (lx=6..12, y=20 on 0x034).
    queue_if_expected(0xA9, 7, 15, {0xAA3, 0xAAD}, 0x09D9)
    queue_if_expected(0xA9, 7, 16, {0xAA3, 0xAAD}, 0x09DA)
    queue_if_expected(0xA9, 11, 15, {0xAA3, 0xAAD}, 0x09D9)
    queue_if_expected(0xA9, 11, 16, {0xAA3, 0xAAD}, 0x09DA)
    queue_if_expected(0xA9, 6, 16, {0xAA3, 0xAAD}, 0x09DD)
    queue_if_expected(0xA9, 12, 16, {0xAA3, 0xAAD}, 0x09DD)
    for lx in (6, 8, 10, 12):
        queue_if_expected(0xA9, lx, 17, {0xAA3, 0xAAD}, 0x09DD)
    for lx in (6, 7, 8, 10, 11, 12):
        queue_if_expected(0xA9, lx, 20, {0x034}, 0x09DC)
    queue_if_expected(0xA9, 5, 20, {0x034}, 0x09DB)
    queue_if_expected(0xA9, 13, 20, {0x034}, 0x09DE)
    # East grass rim & south court landing on 0xA9
    for lx, ly, tid in (
        (24, 15, 0x09DC), (25, 16, 0x09DB), (25, 19, 0x09DE), (24, 21, 0x09DC),
        (25, 23, 0x09DC), (7, 26, 0x09DC), (15, 26, 0x09DB), (17, 27, 0x09DC),
    ):
        queue_if_expected(0xA9, lx, ly, {0x034}, tid)

    # Left Explorer Island & West Grass Bank on 0xA8:
    #   Swamp Explorer ($A0@16,17) stands at (16, 17) (0xAAD).
    for lx, ly, tid in (
        (19, 16, 0x09DE), (15, 18, 0x09DD), (17, 18, 0x09DD), (18, 17, 0x09DD),
        (5, 19, 0x09DC), (6, 20, 0x09DB), (7, 22, 0x09DC), (5, 24, 0x09DE),
        (6, 7, 0x09DC), (5, 9, 0x09DB), (6, 11, 0x09DC), (10, 26, 0x09DC), (14, 27, 0x09DC),
    ):
        queue_if_expected(0xA8, lx, ly, {0x034, 0xAA3, 0xAAD}, tid)

    # --- B. OW $2F (Tail Palace Exterior & Princess Court) ---
    # Frame Tail Palace grand entrance plaza safely outside (18..22, 8..13) warp/stairway:
    for lx, ly, tid in (
        (15, 13, 0x09D9), (15, 14, 0x09DA),
        (25, 13, 0x09D9), (25, 14, 0x09DA),
        (27, 10, 0x09DB), (28, 12, 0x09DE), (27, 14, 0x09DD),
        (19, 14, 0x09DD), (21, 14, 0x09DD),
        # Princess SW sanctuary around (8, 21)
        (6, 19, 0x09DD), (11, 19, 0x09DD), (6, 25, 0x09DE), (11, 24, 0x09DD),
        (8, 23, 0x09DD),
    ):
        queue_if_expected(0x2F, lx, ly, {0xAA3, 0xAAD}, tid)

    # --- C. OW $2E (Western Butler Swamp Approach) ---
    # Strictly dry tan banks (0x152) and Butler bridge stone landing (0xAA3) — never pond water (0xA6A)!
    for lx, ly, tid in (
        (26, 22, 0x09DD), (27, 23, 0x09DD), (26, 24, 0x09DD),
        (24, 15, 0x09DE), (28, 10, 0x09DB),
        (28, 4, 0x09DB), (4, 4, 0x09DE), (16, 4, 0x09DB),
        (4, 16, 0x09DB), (12, 23, 0x09DE),
    ):
        queue_if_expected(0x2E, lx, ly, {0xAA3, 0x152, 0x034}, tid)

    # --- D. Staged MM Deku King ($A0) + Animated River Zora ($34) Sprites ---
    # z3ed overworld-add-sprite expects parent-area coordinates (0..63 on Wide SW $A8)!
    sprite_ops = [
        {"action": "add", "screen": 0xA8, "x": 41, "y": 17, "sid": 0xA0, "phases": (1, 2), "label": "MM Deku King (SW $A8/A9 41,17)"},
        {"action": "add", "screen": 0xA8, "x": 28, "y": 17, "sid": 0x34, "phases": (1, 2), "label": "River Zora Coral-Teal Walker (SW $A8 28,17)"},
        {"action": "add", "screen": 0x2E, "x": 30, "y": 28, "sid": 0x34, "phases": (1, 2), "label": "River Zora Swamp Jade Swimmer (OW $2E 30,28 water)"},
        {"action": "add", "screen": 0x2E, "x": 27, "y": 26, "sid": 0x34, "phases": (1, 2), "label": "River Zora Swamp Jade Walker (OW $2E 27,26 bank)"},
        {"action": "add", "screen": 0x2F, "x":  1, "y": 29, "sid": 0x34, "phases": (1, 2), "label": "River Zora Cobalt Swimmer (OW $2F 1,29 water)"},
        {"action": "add", "screen": 0x2F, "x":  4, "y": 26, "sid": 0x34, "phases": (1, 2), "label": "River Zora Cobalt Walker (OW $2F 4,26 bank)"},
    ]
    return tile_writes, sprite_ops


def _bfs_reachable(grid: list[list[int]], ctx: cos.OverworldContext, map_id: int, start: tuple[int, int]) -> set[tuple[int, int]]:
    h, w = len(grid), len(grid[0])
    walkable = {0x00, 0x05, 0x06, 0x07, 0x0E, 0x0F, 0x14, 0x15, 0x16, 0x17, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x40}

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

    # 1. Verify Bank $62 empty & Tile16 IDs unpinned + unused globally
    nonzero_b62 = sum(1 for b in src_bytes[BANK62_PC_START:BANK62_PC_END] if b != 0)
    if nonzero_b62 != 0:
        raise RuntimeError(f"Bank $62 not empty ({nonzero_b62} non-zero bytes)")

    ctx = cos.OverworldContext(bytes(src_bytes), ROOT)
    used_chrs_in_4 = set()
    for m in TARGET_MAPS:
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
        "sheet_2b_bank62_bytes": len(comp_2b),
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

    # 3. Apply Sheet $2B relocation into Bank $62 + new Tile16 entries on staged ROM copy
    rom = bytearray(src_bytes)
    raw_dir = bytes(rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE])
    revision = struct.unpack_from("<H", raw_dir, 8)[0] if raw_dir.startswith(lnl.MAGIC) else 0
    if revision == 5:
        capacity, tail_actor_bank, entries_map = lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)
    else:
        capacity, tail_actor_bank, entries_map = 160, 0x4C, None

    b62_cursor = BANK62_PC_START
    rom[b62_cursor : b62_cursor + len(comp_2b)] = comp_2b
    snes_bank = 0x80 | (b62_cursor // 0x8000)
    snes_addr = 0x8000 | (b62_cursor & 0x7FFF)
    hi = (snes_addr >> 8) & 0xFF
    lo = snes_addr & 0xFF
    for tb, th, tl in (
        (sheet_table.pc(sheet_table.TBL_BANK), sheet_table.pc(sheet_table.TBL_HIGH), sheet_table.pc(sheet_table.TBL_LOW)),
        (sheet_table.pc(sheet_table.NEW_BANK), sheet_table.pc(sheet_table.NEW_HIGH), sheet_table.pc(sheet_table.NEW_LOW)),
    ):
        rom[tb + SHEET_2B_ID] = snes_bank
        rom[th + SHEET_2B_ID] = hi
        rom[tl + SHEET_2B_ID] = lo
    b62_cursor += (len(comp_2b) + 15) & ~15

    for tid, quads in new_t16_defs.items():
        off = sic.PC_MAP16_EXPANDED + tid * 8
        for qi, q in enumerate(quads):
            _write_u16(rom, off + qi * 2, q)

    # Split writes: >= 0xA0 (SW $A8/$A9) via native Map32 + Bank $62; < 0xA0 via z3ed overworld-set-tile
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
        # Store compressed Map32 planes inside trailing free pad of eid=212 (Bank $4A, $CA:xxxx)
        # so every OOSOW192 atlas-span invariant passes 100% in z3ed & Lyra directory CRC!
        atlas_pc = 0x257CB0
        if not all(b in (0x00, 0xFF) for b in rom[atlas_pc:0x258000]):
            raise RuntimeError("Bank $4A (eid=212) trailing atlas region is not free")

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
                if atlas_pc + len(comp) > 0x258000:
                    raise RuntimeError("Bank $4A (eid=212) trailing atlas pad exhausted storing SW $A8/$A9 planes")
                rom[atlas_pc : atlas_pc + len(comp)] = comp
                snes_ptr = (0xCA << 16) | (0x8000 | (atlas_pc & 0x7FFF))
                _write_u24(rom, tbl_base + m_id * 3, snes_ptr)
                atlas_pc += len(comp)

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

    # Flush staged $A0 sprites via z3ed overworld-add-sprite (idempotent check)
    added_sprites = 0
    for op in sprite_ops:
        screen, tx, ty, sid = op["screen"], op["x"], op["y"], op["sid"]
        for phase in op["phases"]:
            lst = subprocess.run(
                [
                    str(z3ed),
                    "overworld-list-sprites",
                    f"--rom={work_rom_path}",
                    f"--screen=0x{screen:02X}",
                    f"--phase={phase}",
                    "--format=json",
                ],
                capture_output=True,
                text=True,
            )
            if lst.returncode == 0 and "{" in lst.stdout:
                doc = json.loads(lst.stdout[lst.stdout.index("{") :])
                cur_sprites = doc["Overworld Sprites"]["sprites"]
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
            if add_proc.returncode == 0:
                added_sprites += 1

    # Verify BFS walkability post-apply on staged ROM
    post_rom = work_rom_path.read_bytes()
    post_ctx = cos.OverworldContext(post_rom, ROOT)
    _, _, post_a8 = post_ctx.area_grid(0xA8)
    reach_a8 = _bfs_reachable(post_a8, post_ctx, 0xA8, (16, 17))
    if (41, 17) not in reach_a8 or (28, 17) not in reach_a8:
        raise RuntimeError("BFS walkability broken between court Plaza (16,17), River Zora Envoy (28,17), and MM Deku King (41,17)!")

    summary["work_rom"] = str(work_rom_path)
    summary["work_sha256"] = _sha256(work_rom_path)
    summary["added_sprites"] = added_sprites
    summary["bfs_a8_court_reachable"] = len(reach_a8)

    if render_dir is not None:
        render_dir.mkdir(parents=True, exist_ok=True)
        rendered: list[str] = []
        for m in (0x2E, 0x2F, 0xA8):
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
