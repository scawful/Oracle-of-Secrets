#!/usr/bin/env python3
"""Stage the OW $10 Minish Cap mushroom house (D1 Mushroom Grotto door) on a PRIVATE ROM.

Replaces the hollow log at OW $10 cols 5..9, rows 0..4 with the approved
Minish Cap red spotted mushroom house (donor: MC Minish Village map, red house
at (258,458)-(332,532); left half mirrored, 1px dark outline, every pixel
quantized to $10 CGRAM row 2 high half, the forest-floor row).

Graphics (no other map changes):
  * $10 slot 3 loads a new world-0 OOSG sheet $ED instead of default $3D.
    $ED = sheet $3D with the house chars written over chars $10 never draws.
    Kept: $0D4 (used on $10), $0FE (ov10 + Map32UpdateTiles), $0F4-$0F6
    (Map32UpdateTiles_base_legacy). Neighbours keep slot 3 = $FF, which
    ResolveDefaultOWGFXSheet8 (Overworld/ZSCustomOverworld.asm) reloads as the
    world default $3D, so only $10 ever loads $ED. ($ED, not $FC: w0 $FC is claimed by
    kalyxo_water/kalyxo_shore_fc.txt on other branches.)
  * The sheet is source data: Data/graphics/grotto_mushroom/gED.txt plus the
    Data/graphics/source_sprite_sheets.json entry. The build packs it through
    Scripts/Generate/sheet_overrides.py. `--emit-sheet` (re)writes gED.txt.
  * Char indices respect the global OW tile-type table ($0E:9459): house chars
    sit on solid-type indices; row-4 chars that are mostly grass sit on
    walkable-type indices.

Door: the right-of-door cell (8,4) carries chars $0C5/$0C4 in BL/BR, the
existing ValidDoorTypesExpanded House Door pair ($00C5/$00C4), so
Overworld/entrances.asm needs no change.

Writes (all with before-asserts):
  * Tile16 definitions (free IDs from the HIGH end) + 25 $10 cells via z3ed.
  * $10 slot-3 sheet byte, PC $140503: $FF -> $ED.
  * Entrance 0x26 (row 2) tile index, PC $0DBA75: $008E -> $020E (col 7, row 4).
  * D1 exit row 2 (room $004A -> $10) Link Y, PC $016055: $0410 -> $0440.
    Scroll ($0400/$0000) and camera ($046F/$007F) stay: the area top clamps them.
Refuses to write the live project ROM or anything under Roms/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Build"))
sys.path.insert(0, str(ROOT / "Scripts/Tools"))
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
import check_overworld_seams as cos  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402
import struct  # noqa: E402

LIVE_PROJECT_ROM = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
DONOR = Path.home() / ("Zelda/Graphics/Minish/Game Boy Advance - The Legend of Zelda_ The Minish Cap"
                       " - Maps - Minish Village.gif")
DONOR_BOX = (258, 458, 332, 532)
DONOR_SHA256 = None  # filled at runtime; printed for provenance

MAP = 0x10
X0, Y0, COLS, ROWS = 5, 0, 5, 5            # house box in Tile16 cells
BG_ROWS = [0x0004, 0x0004, 0x0004, 0x0030, 0x0034]  # ground under the house, by row
SPRITE_BOTTOM = 78                          # mock: house bottom at y=78
MAT_TOP, MAT_HALF = 74, 19                  # doorstep mat rows 74..79, half-width 19..22 px
PAL_ROW = 2                                 # CGRAM row 2, high half (slot 3 is a high slot)
# Donor colour -> row-2-high index (1 outline 293129, 2 735a42, 3 9c7b52, 4 bd9c6b,
# 5 6b3939, 6 945252, 7 bdb58c). Empty = nearest colour, which reproduces the
# approved veto mock (cream cap, red ring, light spots). RED_CAP_MAP is the
# auditioned alternative (red cap, dark-red shading); it reads muddy under the
# $10 canopy overlay, so it is not used.
DONOR_MAP: dict[tuple[int, int, int], int] = {}
RED_CAP_MAP = {
    (0xF0, 0x90, 0x60): 6, (0xE0, 0x70, 0x60): 6, (0xC8, 0x50, 0x60): 5, (0xA8, 0x38, 0x60): 5,
    (0x80, 0x38, 0x60): 5, (0xF8, 0xC0, 0x68): 4, (0xF8, 0xF0, 0x70): 7, (0xC8, 0xB8, 0xB8): 7,
    (0x38, 0x38, 0x30): 1, (0x28, 0x38, 0x38): 1, (0x80, 0x58, 0x38): 2, (0xA8, 0x80, 0x30): 3,
    (0xB8, 0x98, 0x70): 4,
}

SHEET_ID = 0xED
SLOT = 3
BASE_SHEET = 0x3D
CHAR_BASE = SLOT * 64
PRESERVE = {0x0D4, 0x0FE, 0x0F4, 0x0F5, 0x0F6}
DOOR_CELL = (7, 4)
DOOR_PAIR = (0x0C5, 0x0C4)                  # (BL, BR) of the cell right of the door
SHEET_TXT = ROOT / "Data/graphics/grotto_mushroom/gED.txt"
# $ED chars owned by Scripts/Generate/stage_grotto_mushroom_dress.py (its FC_FREE list).
# gED.txt may carry dress art there; this stager neither checks nor rewrites them.
DRESS_OWNED = {0x0CF, 0x0D6, 0x0DD, 0x0DF, 0x0E3, 0x0E4, 0x0E8, 0x0EC, 0x0ED, 0x0EE, 0x0EF,
               0x0F7, 0x0FB, 0x0FC, 0x0FD, 0x0FF}

RESERVED_TILE16 = {0x07F7, 0x07F9, 0x0FFC, 0x0FFD}  # ow-toadstool + OverworldDoorStyles pins

SLOT_BYTE_PC = 0x140480 + MAP * 8 + SLOT   # ZS pool table the game reads (!SPECIAL_OVERWORLD_NATIVE = 0)
LYRA_GFX_FAMILY = 6                        # Lyra directory "gfx" table (what yaze/z3ed render)
GFX_ROW = bytes([0x3A, 0x3B, 0x3C, 0xFF, 0x57, 0x4C, 0xFF, 0x5B])
ENT_ROW = 2
EXIT_ROW = 2
NEW_DOOR_TILE = (DOOR_CELL[1] * 64 + DOOR_CELL[0]) * 2   # $020E
NEW_LINK_Y = 0x0400 + DOOR_CELL[1] * 16                  # $0440

# (pc, size, before, after, label)
BYTE_EDITS = [
    (SLOT_BYTE_PC, 1, 0xFF, SHEET_ID, "$10 slot-3 sheet (ZS pool)"),
    (0x0DBA71 + ENT_ROW * 2, 2, 0x008E, NEW_DOOR_TILE, "entrance 0x26 tile index"),
    (0x016051 + EXIT_ROW * 2, 2, 0x0410, NEW_LINK_Y, "D1 exit Link Y"),
]
# Fields that must match but are not written.
BYTE_ASSERTS = [
    (0x0DB96F + ENT_ROW * 2, 2, 0x0010, "entrance row 2 screen"),
    (0x0DBB73 + ENT_ROW, 1, 0x26, "entrance row 2 id"),
    (0x015D8A + EXIT_ROW * 2, 2, 0x004A, "exit row 2 room"),
    (0x015E28 + EXIT_ROW, 1, 0x10, "exit row 2 map"),
    (0x015F15 + EXIT_ROW * 2, 2, 0x0400, "exit row 2 scroll Y"),
    (0x015FB3 + EXIT_ROW * 2, 2, 0x0000, "exit row 2 scroll X"),
    (0x0160EF + EXIT_ROW * 2, 2, 0x0070, "exit row 2 Link X"),
    (0x01618D + EXIT_ROW * 2, 2, 0x046F, "exit row 2 camera Y"),
    (0x01622B + EXIT_ROW * 2, 2, 0x007F, "exit row 2 camera X"),
]
BEFORE_CELLS = [
    [0x0004, 0x0050, 0x0051, 0x0052, 0x0004],
    [0x0004, 0x005E, 0x0080, 0x005F, 0x0081],
    [0x004C, 0x005E, 0x0056, 0x005F, 0x0004],
    [0x0030, 0x0061, 0x0062, 0x0063, 0x0030],
    [0x0036, 0x0066, 0x0067, 0x0068, 0x0034],
]


# --------------------------------------------------------------------------- art
def build_sprite(pal7: list[tuple[int, int, int]]) -> list[list[int]]:
    """Donor house -> symmetric index grid (-1 transparent, 0..6 = palette index-1)."""
    from PIL import Image
    src = Image.open(DONOR).convert("RGB").crop(DONOR_BOX)

    def is_bg(c):
        r, g, b = c
        return (g > r + 18 and g > b + 10) or (abs(r - 0x5F) < 6 and abs(g - 0x97) < 8 and b > 200)

    def nearest(c):
        if DONOR_MAP and c in DONOR_MAP:
            return DONOR_MAP[c] - 1
        r, g, b = c
        return min(range(len(pal7)), key=lambda i: (pal7[i][0] - r) ** 2 * 3
                   + (pal7[i][1] - g) ** 2 * 4 + (pal7[i][2] - b) ** 2 * 2)

    w, h = src.size
    idx = [[-1] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            c = src.getpixel((x, y))
            if not is_bg(c):
                idx[y][x] = nearest(c)
    ys = [y for y in range(h) if any(v >= 0 for v in idx[y])]
    xs = [x for x in range(w) if any(idx[y][x] >= 0 for y in range(h))]
    idx = [row[min(xs):max(xs) + 1] for row in idx[min(ys):max(ys) + 1]]
    h, w = len(idx), len(idx[0])
    lw = (w + 1) // 2
    sym = [[-1] * (lw * 2) for _ in range(h)]
    for y in range(h):
        for x in range(lw):
            sym[y][x] = sym[y][lw * 2 - 1 - x] = idx[y][x]
    # 1px outline in the darkest row colour (index 0 -> CGRAM colour 1).
    o = [[-1] * (lw * 2 + 2) for _ in range(h + 2)]
    for y in range(h):
        for x in range(lw * 2):
            o[y + 1][x + 1] = sym[y][x]
    edge = [(x, y) for y in range(h + 2) for x in range(lw * 2 + 2) if o[y][x] < 0 and any(
        0 <= x + dx < lw * 2 + 2 and 0 <= y + dy < h + 2 and o[y + dy][x + dx] >= 0
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
    for x, y in edge:
        o[y][x] = 0
    return o


def flip(t, hf=False, vf=False):
    return sic.flip_tile8(t, hf, vf)


class Plan:
    """Everything derived from the base ROM: new chars, sheet, Tile16 words, cells."""

    def __init__(self, rom: bytes):
        self.rom = rom
        self.ctx = cos.OverworldContext(rom, ROOT)
        pal = sic.decode_overworld_palette_128(rom, MAP)
        self.row = [pal[PAL_ROW * 16 + 8 + k] for k in range(8)]
        self.pal128 = pal
        self.sprite = build_sprite(self.row[1:])
        self.slots = sic.load_overworld_slot_chars(rom, MAP)
        self.base_sheet = sic.decode_sheet_chars(rom, [BASE_SHEET])[BASE_SHEET]
        self.tt = rom[sic.PC_TILETYPE:sic.PC_TILETYPE + 0x200]
        self._compose()
        self._assign()

    # --- canvas -----------------------------------------------------------
    def _bg_word(self, cx: int, cy: int) -> int:
        """Tile8 word of the ground under char (cx, cy) of the 10x10 box."""
        t16 = BG_ROWS[cy // 2]
        return self.ctx.tile16_words(MAP, t16)[(cy % 2) * 2 + (cx % 2)]

    def _word_pixels(self, w: int) -> tuple[int, ...]:
        c = w & 0x3FF
        return flip(self.slots[c // 64][c % 64], bool(w >> 14 & 1), bool(w >> 15 & 1))

    def _compose(self) -> None:
        W, H = COLS * 16, ROWS * 16
        sp = self.sprite
        sh, sw = len(sp), len(sp[0])
        ox, oy = W // 2 - sw // 2, SPRITE_BOTTOM - sh
        self.sprite_origin = (ox, oy)
        house = [[-1] * W for _ in range(H)]
        for y in range(sh):
            for x in range(sw):
                if sp[y][x] >= 0 and 0 <= y + oy < H and 0 <= x + ox < W:
                    house[y + oy][x + ox] = sp[y][x] + 1
        # Doorstep mat under the door (MC houses sit on a dirt path). It also
        # gives the door's flanking chars the House Door pair art.
        for y in range(MAT_TOP, H):
            half = MAT_HALF + (y - MAT_TOP + 1) // 2
            x0, x1 = W // 2 - half, W // 2 + half - 1
            for x in range(x0, x1 + 1):
                if house[y][x] >= 0:
                    continue
                xm = min(x - x0, x1 - x)
                if xm == 0 or y == H - 1:
                    house[y][x] = 1
                else:
                    house[y][x] = 2 if (xm + y) % 4 == 0 else 3
        self.house = house
        # Per char: None = keep ground word, else 64 palette indices.
        self.chars: dict[tuple[int, int], tuple[int, ...] | None] = {}
        self.coverage: dict[tuple[int, int], float] = {}
        for cy in range(ROWS * 2):
            for cx in range(COLS):  # left half; right half mirrors
                bw = self._bg_word(cx, cy)
                same_row = ((bw >> 10) & 7) == PAL_ROW and (bw & 0x3FF) // 64 in sic.HIGH_PALETTE_SLOTS
                bpx = self._word_pixels(bw)
                px, n = [], 0
                for yy in range(8):
                    for xx in range(8):
                        v = house[cy * 8 + yy][cx * 8 + xx]
                        if v >= 0:
                            n += 1
                            px.append(v)
                        else:
                            px.append(bpx[yy * 8 + xx] if same_row else 0)
                self.coverage[(cx, cy)] = n / 64
                self.chars[(cx, cy)] = tuple(px) if n else None

    # --- char + Tile16 assignment -------------------------------------------
    def _assign(self) -> None:
        free = [c for c in range(CHAR_BASE, CHAR_BASE + 64) if c not in PRESERVE and c not in DOOR_PAIR]
        walk_free = [c for c in free if cos.classify_tiletype(self.tt[c]) == "walkable"]
        solid_free = [c for c in free if cos.classify_tiletype(self.tt[c]) == "solid"]
        need_walk = lambda k: k[1] == ROWS * 2 - 1 or (k[1] >= (ROWS - 1) * 2 and self.coverage[k] < 0.5)  # noqa: E731
        door_l = DOOR_CELL[0] - X0 - 1   # cell left of the door (6,4) mirrors to (8,4)
        # (8,4).BL = hflip((6,4).BR) -> $0C5 ; (8,4).BR = hflip((6,4).BL) -> $0C4
        forced = {(door_l * 2 + 1, DOOR_CELL[1] * 2 + 1): DOOR_PAIR[0],
                  (door_l * 2, DOOR_CELL[1] * 2 + 1): DOOR_PAIR[1]}
        self.char_index: dict[tuple[int, ...], tuple[int, bool, bool]] = {}
        self.new_chars: dict[int, tuple[int, ...]] = {}
        order = sorted(forced, key=lambda k: forced[k]) + [k for k in sorted(self.chars, key=lambda k: (k[1], k[0])) if k not in forced]
        self.placement: dict[tuple[int, int], tuple[int, bool, bool]] = {}
        for k in order:
            px = self.chars[k]
            if px is None:
                continue
            hit = None
            for hf in (False, True):
                for vf in (False, True):
                    t = flip(px, hf, vf)
                    if t in self.char_index and k not in forced:
                        c, h0, v0 = self.char_index[t]
                        hit = (c, h0 ^ hf, v0 ^ vf)
                        break
                if hit:
                    break
            if hit and (cos.classify_tiletype(self.tt[hit[0]]) == "walkable") == need_walk(k):
                self.placement[k] = hit
                continue
            if k in forced:
                c = forced[k]
            else:
                pool = walk_free if need_walk(k) else solid_free
                if not pool:
                    raise SystemExit(f"out of {'walkable' if need_walk(k) else 'solid'}-type chars in slot {SLOT}")
                c = pool.pop(0)
            self.new_chars[c] = px
            self.char_index.setdefault(px, (c, False, False))
            self.placement[k] = (c, False, False)
        # Sheet: base $3D with the new chars.
        sheet = [list(t) for t in self.base_sheet]
        for c, px in self.new_chars.items():
            sheet[c - CHAR_BASE] = list(px)
        self.sheet_chars = [tuple(t) for t in sheet]
        grid = [[0] * 128 for _ in range(32)]
        for i, t in enumerate(self.sheet_chars):
            tx, ty = (i % 16) * 8, (i // 16) * 8
            for yy in range(8):
                for xx in range(8):
                    grid[ty + yy][tx + xx] = t[yy * 8 + xx]
        self.sheet_grid = grid
        self.sheet_raw = sheet_codec.grid_to_sheet(grid)
        # Tile8 words for every char of the 10x10 box.
        words: dict[tuple[int, int], int] = {}
        for cy in range(ROWS * 2):
            for cx in range(COLS * 2):
                lx = cx if cx < COLS else COLS * 2 - 1 - cx
                mirror = cx >= COLS
                key = (lx, cy)
                if self.chars[key] is None:
                    words[(cx, cy)] = self._bg_word(cx, cy)
                    continue
                c, hf, vf = self.placement[key]
                hf ^= mirror
                words[(cx, cy)] = (c & 0x3FF) | (PAL_ROW << 10) | (int(hf) << 14) | (int(vf) << 15)
        self.words = words
        cells = {}
        for ty in range(ROWS):
            for tx in range(COLS):
                q = tuple(words[(tx * 2 + dx, ty * 2 + dy)] for dy in (0, 1) for dx in (0, 1))
                cells[(X0 + tx, Y0 + ty)] = q
        self.cell_words = cells

    def door_pair_ok(self) -> bool:
        q = self.cell_words[(DOOR_CELL[0] + 1, DOOR_CELL[1])]
        return (q[2] & 0x1FF, q[3] & 0x1FF) == DOOR_PAIR


# ------------------------------------------------------------------- utilities
def find_z3ed() -> str:
    env = os.environ.get("OOS_Z3ED_BIN")
    if env:
        return env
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


def rd(buf: bytes, pc: int, size: int) -> int:
    return int.from_bytes(buf[pc:pc + size], "little")


def free_tile16(z3ed: str, roms: list[Path]) -> list[int]:
    sets = []
    for r in roms:
        proc = subprocess.run([z3ed, "overworld-tile16-refs", f"--rom={r}", "--free", f"--asm-root={ROOT}",
                               f"--pins={ROOT}/Data/tile16_pins.json", "--format=json"],
                              capture_output=True, text=True)
        t = proc.stdout
        d = json.loads(t[t.find("{"):])

        def find(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k.lower() == "free" and isinstance(v, list):
                        return v
                    x = find(v)
                    if x is not None:
                        return x
            return None
        ids = find(d) or []
        sets.append({int(x, 16) if isinstance(x, str) else int(x) for x in ids})
    common = set.intersection(*sets) - RESERVED_TILE16
    return sorted(common, reverse=True)


def changed_ranges(a: bytes, b: bytes) -> list[tuple[int, int]]:
    out, start = [], None
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            if start is None:
                start = i
            last = i
        elif start is not None and i - last > 16:
            out.append((start, last))
            start = None
    if start is not None:
        out.append((start, last))
    return out


def _char_cells(c: int):
    i = c - CHAR_BASE
    return [((i // 16) * 8 + y, (i % 16) * 8 + x) for y in range(8) for x in range(8)]


def masked_grid(grid: list[list[int]]) -> list[list[int]]:
    """Copy of a sheet grid with the dress-owned chars zeroed (comparison key)."""
    g = [list(r) for r in grid]
    for c in DRESS_OWNED:
        for y, x in _char_cells(c):
            g[y][x] = 0
    return g


def emit_sheet(plan: Plan) -> None:
    """(Re)write gED.txt house chars; keep any dress chars already in the file."""
    SHEET_TXT.parent.mkdir(parents=True, exist_ok=True)
    grid = [list(r) for r in plan.sheet_grid]
    dress_lines = []
    if SHEET_TXT.exists():
        old = sheet_codec.text_to_grid(SHEET_TXT.read_text())
        for c in DRESS_OWNED:
            for y, x in _char_cells(c):
                grid[y][x] = old[y][x]
        dress_lines = [ln + "\n" for ln in SHEET_TXT.read_text().splitlines() if ln.startswith("# Dress chars")]
    header = (f"# OOSG world-0 sheet ${SHEET_ID:02X}: OW $10 slot-3 copy of sheet ${BASE_SHEET:02X} with the\n"
              f"# Minish Cap mushroom house chars {', '.join(f'${c:03X}' for c in sorted(plan.new_chars))}.\n"
              + "".join(dress_lines)
              + "# Generated by Scripts/Generate/stage_grotto_mushroom.py --emit-sheet; do not hand-edit.\n")
    SHEET_TXT.write_text(header + sheet_codec.grid_to_text(grid))


def write_preview_rom(plan: Plan, staged: bytes, path: Path) -> None:
    """PREVIEW ONLY (never ship): pack gED into empty bank $47 and point the bank-$23
    global table at it so z3ed/yaze render $ED from an unbuilt editable ROM. The real
    build packs the sheet via sheet_overrides.py and the OOSG world-0 window."""
    guard(path)
    rom = bytearray(staged)
    start = 0x238000  # PC of $47:8000; empty in the editable base (sheet_overrides reservation)
    stream = lz2.compress(sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(SHEET_TXT.read_text())))
    if any(rom[start:start + len(stream)]):
        sys.exit("preview: bank $47 is not empty; refusing")
    rom[start:start + len(stream)] = stream
    snes = 0x478000
    rom[0x11FD00 + SHEET_ID], rom[0x11FE00 + SHEET_ID], rom[0x11FF00 + SHEET_ID] = (
        snes >> 16, (snes >> 8) & 0xFF, snes & 0xFF)
    path.write_bytes(bytes(rom))
    print(f"preview ROM (not for shipping) -> {path}")


def render_preview(plan: Plan, base_png: Path, out_png: Path) -> None:
    """Paint the planned cells over a 1x z3ed render of the base map (no ROM write).

    z3ed renders $10 under its translucent canopy overlay ($9E), which measures as
    out = c/2 + (16,16,7) on this map; apply the same blend so the preview matches.
    """
    from PIL import Image
    img = Image.open(base_png).convert("RGBA")
    slots = dict(plan.slots)
    slots[SLOT] = list(plan.sheet_chars)
    for (x, y), q in plan.cell_words.items():
        tile = sic.render_tile16_rgba(q, slots, plan.pal128).convert("RGB")
        tile = tile.point(lambda v: v // 2 + 16)
        r, g, b = tile.split()
        b = b.point(lambda v: v - 9)
        img.paste(Image.merge("RGB", (r, g, b)), (x * 16, y * 16))
    img.save(out_png)


# ------------------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--emit-sheet", action="store_true", help=f"(re)write {SHEET_TXT.relative_to(ROOT)}")
    ap.add_argument("--preview", nargs=2, type=Path, metavar=("BASE_RENDER_PNG", "OUT_PNG"))
    ap.add_argument("--free-from", type=Path, action="append", default=[],
                    help="extra ROM(s) whose Tile16 free list must also contain the chosen IDs")
    ap.add_argument("--preview-rom", type=Path, help="also write a render-only copy with $ED packed in bank $47")
    args = ap.parse_args()

    base = args.base.read_bytes()
    plan = Plan(base)
    if not plan.door_pair_ok():
        if args.out or args.emit_sheet:
            sys.exit("door cell pair mismatch")
        print("WARNING: door cell pair mismatch (preview only)")
    digest = hashlib.sha256(plan.sheet_raw).hexdigest()
    print(f"donor sha256 {hashlib.sha256(DONOR.read_bytes()).hexdigest()}")
    print(f"sprite {len(plan.sprite[0])}x{len(plan.sprite)} at {plan.sprite_origin} in the "
          f"{COLS * 16}x{ROWS * 16} box; new chars {len(plan.new_chars)}: "
          + " ".join(f"${c:03X}" for c in sorted(plan.new_chars)))
    print(f"sheet ${SHEET_ID:02X} decoded_sha256 {digest}")
    if args.emit_sheet:
        emit_sheet(plan)
        print(f"wrote {SHEET_TXT}")
    if args.preview:
        render_preview(plan, *args.preview)
        print(f"preview {args.preview[1]}")
    if not args.out:
        return 0

    guard(args.out)
    if not SHEET_TXT.exists() or masked_grid(sheet_codec.text_to_grid(SHEET_TXT.read_text())) != masked_grid(plan.sheet_grid):
        sys.exit(f"{SHEET_TXT.relative_to(ROOT)} is missing or stale (house chars); run with --emit-sheet")
    file_digest = hashlib.sha256(sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(SHEET_TXT.read_text()))).hexdigest()
    spec = json.loads((ROOT / "Data/graphics/source_sprite_sheets.json").read_text())
    entry = [e for e in spec["sheets"] if e.get("global_sheet", "").upper() == f"0X{SHEET_ID:02X}"
             and 0 in e.get("worlds", []) and not e.get("flag")]
    if not entry or entry[0]["decoded_sha256"] != file_digest:
        sys.exit(f"source_sprite_sheets.json world-0 ${SHEET_ID:02X} entry missing or decoded_sha256 != {file_digest} (gED.txt)")

    # Before-asserts.
    bad = []
    g = plan.ctx.screen_grid(MAP)
    for ty in range(ROWS):
        for tx in range(COLS):
            if g[Y0 + ty][X0 + tx] != BEFORE_CELLS[ty][tx]:
                bad.append(f"${MAP:02X} ({X0 + tx},{Y0 + ty}) expected {BEFORE_CELLS[ty][tx]:04X} got {g[Y0 + ty][X0 + tx]:04X}")
    for pc, size, before, _after, label in BYTE_EDITS:
        if rd(base, pc, size) != before:
            bad.append(f"{label} @PC {pc:06X}: expected {before:0{size * 2}X} got {rd(base, pc, size):0{size * 2}X}")
    for pc, size, want, label in BYTE_ASSERTS:
        if rd(base, pc, size) != want:
            bad.append(f"{label} @PC {pc:06X}: expected {want:0{size * 2}X} got {rd(base, pc, size):0{size * 2}X}")
    if base[SLOT_BYTE_PC - SLOT:SLOT_BYTE_PC - SLOT + 8] != GFX_ROW:
        bad.append("$10 ZS pool gfx row differs from 3A 3B 3C FF 57 4C FF 5B")
    lyra = lnl.read_native_directory(base, experimental_page_tile16=True)
    if lyra is None:
        bad.append("no OOSOW192 native directory")
    else:
        lyra_row_pc = lnl.pc(lyra[2][LYRA_GFX_FAMILY][0]) + MAP * 8
        if base[lyra_row_pc:lyra_row_pc + 8] != GFX_ROW:
            bad.append(f"$10 Lyra gfx row @PC {lyra_row_pc:06X} differs from 3A 3B 3C FF 57 4C FF 5B")
    if bad:
        sys.exit("base drift:\n  " + "\n  ".join(bad))

    z3ed = find_z3ed()
    free = free_tile16(z3ed, [args.base] + args.free_from)
    uniq: dict[tuple[int, ...], int] = {}
    cell_tile: dict[tuple[int, int], int] = {}
    for cell in sorted(plan.cell_words, key=lambda c: (c[1], c[0])):
        q = plan.cell_words[cell]
        bg = BG_ROWS[cell[1] - Y0]
        if q == plan.ctx.tile16_words(MAP, bg):
            cell_tile[cell] = bg
            continue
        if q not in uniq:
            if not free:
                sys.exit("ran out of free Tile16 IDs")
            uniq[q] = free.pop(0)
        cell_tile[cell] = uniq[q]
    defs = [{"id": f"0x{tid:03X}", "quads": [f"0x{w:04X}" for w in q]} for q, tid in uniq.items()]
    print(f"Tile16 defs {len(defs)}: " + " ".join(d["id"] for d in defs))

    with tempfile.TemporaryDirectory() as td:
        dp = Path(td) / "defs.json"
        dp.write_text(json.dumps(defs))
        r = run_json([z3ed, "overworld-tile16-define", f"--rom={args.base}", f"--defs={dp}", f"--out={args.out}"])
        print("tile16-define:", {k: r.get(k) for k in ("problem_count", "lyra_layout", "defined")})
        cp = Path(td) / "changes.json"
        cp.write_text(json.dumps([{"map": f"0x{MAP:02X}", "x": x, "y": y, "tile": f"0x{t:04X}"}
                                  for (x, y), t in sorted(cell_tile.items())]))
        r = run_json([z3ed, "overworld-set-tiles", f"--rom={args.out}", "--changes", str(cp), "--write", "--format", "json"])
        info = r.get("Overworld Tiles Write", r)
        print("set-tiles:", {k: info.get(k) for k in ("verified_grid", "bytes_outside_save_ranges", "readback_mismatches")})
        if not info.get("verified_grid") or int(info.get("readback_mismatches", -1)) != 0:
            sys.exit("set-tiles safety check failed")
        for bak in args.out.parent.glob(args.out.name + "_backup_*"):
            bak.unlink()

    out = bytearray(args.out.read_bytes())
    for pc, size, _before, after, label in BYTE_EDITS:
        out[pc:pc + size] = after.to_bytes(size, "little")
        print(f"wrote {label} @PC {pc:06X} = {after:0{size * 2}X}")
    # Lyra directory gfx row (yaze/z3ed view), then reseal the directory CRCs
    # (same pattern as Scripts/Generate/install_sky_cloud_cliffs_kit.py).
    capacity, bank, entries = lnl.read_native_directory(bytes(out), experimental_page_tile16=True)
    lyra_pc = lnl.pc(entries[LYRA_GFX_FAMILY][0]) + MAP * 8 + SLOT
    if out[lyra_pc] != 0xFF:
        sys.exit(f"Lyra gfx slot byte @PC {lyra_pc:06X} is {out[lyra_pc]:02X}, expected FF")
    out[lyra_pc] = SHEET_ID
    print(f"wrote $10 slot-3 sheet (Lyra directory) @PC {lyra_pc:06X} = {SHEET_ID:02X}")
    revision = struct.unpack_from("<H", out, lnl.DIRECTORY_PC + 8)[0]
    sealed = lnl._encode_native_directory(bytes(out), [(eid, a, r) for eid, (a, r) in entries.items()],
                                          tail_actor_bank=bank, capacity=capacity, revision=revision)
    out[lnl.DIRECTORY_PC:lnl.DIRECTORY_PC + len(sealed)] = sealed
    lnl.read_native_directory(bytes(out), experimental_page_tile16=True)  # CRC re-check
    args.out.write_bytes(bytes(out))
    if args.preview_rom:
        write_preview_rom(plan, bytes(out), args.preview_rom)

    # Readback.
    octx = cos.OverworldContext(bytes(out), ROOT)
    og = octx.screen_grid(MAP)
    for (x, y), t in cell_tile.items():
        if og[y][x] != t or octx.tile16_words(MAP, t) != plan.cell_words[(x, y)]:
            sys.exit(f"readback mismatch at ({x},{y})")
    ents = [e for e in octx.read_entrances() if e["entrance_id"] == 0x26]
    exits = [e for e in octx.read_exits() if e["exit_id"] == EXIT_ROW]
    print("entrance 0x26:", [(hex(e["map_id"]), e["local_tile_x"], e["local_tile_y"]) for e in ents])
    print("exit row 2:", [(hex(e["room_id"]), hex(e["map_id"]), e["local_px_x"], e["local_px_y"]) for e in exits])
    print("PC ranges written:")
    for a, b in changed_ranges(base, bytes(out)):
        print(f"  {a:06X}-{b:06X} ({b - a + 1} B)")
    print(f"staged {len(cell_tile)} cells -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
