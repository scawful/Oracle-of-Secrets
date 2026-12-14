#!/usr/bin/env python3
"""Generate, verify, and preview Eon Abyss GBC interior sheets, palettes, and ASM tables.

Declarative style definitions live in Dungeons/Data/abyss_gbc/styles.json.
Build reads room headers, object words, and BG sheets from a ROM plus GBC donor
tilesets (prebuilt gbc_interiors directory and/or local oracles-disasm clone),
and writes Dungeons/Data/abyss_gbc/:
  styles.json           declarative style definitions (source of truth)
  <style>.<sheet>.txt   GBC version of a modified BG sheet (sheet_codec text grid)
  <style>.<sheet>.lz2   the same sheet, LC-LZ2 compressed
  abyss_gbc.asm         room style table, sheet map, stream pointers, palettes
  coverage.json         styles digest, palettes, donor vs posterized char coverage

Usage:
  python3 Scripts/Generate/gen_abyss_gbc.py build --rom <rom.sfc> [--donor <dir>] [--oracles-disasm <dir>]
  python3 Scripts/Generate/gen_abyss_gbc.py --check [--rom <rom.sfc>] [--donor <dir>] [--oracles-disasm <dir>]
  python3 Scripts/Generate/gen_abyss_gbc.py --preview-room 0x002[,0x00F,...] --rom <rom.sfc> --out <sheet.png>
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import difflib
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Tools"))
import oracle_render
sys.path.insert(0, str(Path(__file__).resolve().parent))
import abyss_gbc_custom_styles as custom_styles  # noqa: E402
import gen_wall_profiles as gw  # noqa: E402
import lz2  # noqa: E402
import sheet_codec as sc  # noqa: E402
import sheet_table as st  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "Dungeons/Data/abyss_gbc"
DEFAULT_STYLES = OUT / "styles.json"
DEFAULT_DISASM = Path("/Users/scawful/src/third_party/oracles-disasm")
DEFAULT_SODACOMA = Path("/Users/scawful/Zelda/Graphics/New Tileset (v2)")
BANK_CAPACITY = 0x8000
BANK5B_CAPACITY = 0x5BEE00 - 0x5B8000  # reserve $5BEE00..$5BFFFF strictly for GlaciaCave_*
BANK56_START = 0x56B800
BANK56_END = 0x570000
BANK56_CAPACITY = BANK56_END - BANK56_START
# 4th LZ2 overflow segment in Bank $72: strictly above AbyssGbcMiniBoss ($728000..$72BFFF + 2 KiB buffer)
# and strictly below the wall-kit slice 1 streams (gen_wall_profiles STREAM_BANK_RANGES $72CC80..$72E5FF;
# then S1/S2/D3 door tables from $72E600 and AbyssGbcSpr_Sheet_AC/AD from $72F000).
BANK72_START = 0x72C800
BANK72_END = 0x72CC80
BANK72_CAPACITY = BANK72_END - BANK72_START
# 5th/6th LZ2 overflow segments: the dead tails of the Extra Mask sheet banks
# (Core/Generated/extra_mask_sheets.asm). Frog ends at $7CF01F and Fierce Deity's
# sword/VFX pack ends at $7DF4BF (both fixed-size `assert ==`); the packer no
# longer zero-fills these tails. Claims: abyss_gbc_jabu_bank7c/7d_tail.
BANK7C_START = 0x7CF020
BANK7C_END = 0x7D0000
BANK7C_CAPACITY = BANK7C_END - BANK7C_START
BANK7D_START = 0x7DF4C0
BANK7D_END = 0x7E0000
BANK7D_CAPACITY = BANK7D_END - BANK7D_START
# 7th/8th LZ2 overflow segments: verified zero-filled interior tails before existing
# bank claims (Items/tap_roll.asm ends at $5EC2A7 before deku_stick_oam_bank5e at $5ECC00;
# Overworld/world_map.asm ends at $41D0BF before wall_kit_streams_bank41_tail at $41D800).
# Claims: abyss_gbc_bank5e_tail ($5EC400-$5ECBFF, 2,048 B), abyss_gbc_bank41_tail ($41D180-$41D7FF, 1,664 B).
BANK5E_START = 0x5EC400
BANK5E_END = 0x5ECC00
BANK5E_CAPACITY = BANK5E_END - BANK5E_START
BANK41_START = 0x41D180
BANK41_END = 0x41D800
BANK41_CAPACITY = BANK41_END - BANK41_START
BANK5A_FIRST_FIT_MARGIN = 0x80
CODE_RESERVE = 0x0300  # headroom reserved for Dungeons/abyss_gbc_interiors.asm code in Bank $5A
DUNG_ANIM_TABLE_SNES = 0x02811E
SHARED_ANIM_SHEET = 0x5C
OOSG_HEADER_SNES = 0x0FFED0
OOSG_WINDOW_BASE = 0xDF
OOSG_WINDOW_COUNT = 32
OOSG_DUNGEON_WORLD = 3


def dungeon_sheet_ptr(rom: bytes, sheet_id: int) -> int:
    """Resolve indoor BG sheet pointer, honoring OOSG World-3 ($DF..$FE) overrides.

    At SNES runtime indoors ($1B != 0), GfxSheet_ResolveDP (Core/gfx_sheet_table.asm)
    resolves global sheets $DF..$FE through the OOSG World-3 (Dungeon) window table
    rather than the flat bank-$23 array. Reading bank $23 directly for $DF..$FE
    pulls stale base-ROM / overworld sheets (e.g. $EB Sky OW or $E9 base/Glacia)
    instead of the compiled World-3 dungeon sheets.
    """
    if OOSG_WINDOW_BASE <= sheet_id < OOSG_WINDOW_BASE + OOSG_WINDOW_COUNT:
        hdr_pc = st.pc(OOSG_HEADER_SNES)
        if len(rom) >= hdr_pc + 32 and rom[hdr_pc:hdr_pc + 4] == b"OOSG":
            hdr = rom[hdr_pc:hdr_pc + 32]
            wbase, wcount, worlds = hdr[6], hdr[7], hdr[8]
            plane_stride = int.from_bytes(hdr[10:12], "little")
            tables_snes = int.from_bytes(hdr[12:16], "little")
            if (
                wbase == OOSG_WINDOW_BASE
                and wcount == OOSG_WINDOW_COUNT
                and worlds > OOSG_DUNGEON_WORLD
                and plane_stride == worlds * wcount
                and (tables_snes & 0xFFFF) >= 0x8000
                and ((tables_snes >> 16) & 0x7F) < 0x7E
            ):
                tables_pc = st.pc(tables_snes)
                idx = OOSG_DUNGEON_WORLD * wcount + (sheet_id - wbase)
                if tables_pc + 2 * plane_stride + idx < len(rom):
                    bk = rom[tables_pc + idx]
                    hi = rom[tables_pc + plane_stride + idx]
                    lo = rom[tables_pc + 2 * plane_stride + idx]
                    snes = (bk << 16) | (hi << 8) | lo
                    if (
                        snes not in (0x000000, 0xFFFFFF)
                        and (snes & 0xFFFF) >= 0x8000
                        and ((snes >> 16) & 0x7F) < 0x7E
                    ):
                        return snes
    return st.ptr(rom, sheet_id)


# Object -> (donor metatile, shape). Shapes give word k's (col, row) in the object.
# Draw orders checked against vanilla bank $01 (usdasm):
#   COLMAJ_2x4  RoomDraw_Rightwards2x4*          walls $001-$004
#   ROWMAJ_4x2  RoomDraw_Downwards4x2*  $01B220  walls $061-$064
#   COLMAJ_4x4  RoomDraw_4x4 / 4x4Corner_BothBG  $0197ED / $019813, corners $100-$10F
#               RoomDraw_AutoStairs_*MultiLayer  $01A25D / $01A31C, stairs
#   COLMAJ_2x2  RoomDraw_Rightwards2x2 $019895 / Downwards2x2 $01B2AF, deep walls
COLMAJ_2x4 = [(k // 4, k % 4) for k in range(8)]
ROWMAJ_4x2 = [(k % 4, k // 4) for k in range(8)]
COLMAJ_4x4 = [(k // 4, k % 4) for k in range(16)]
COLMAJ_2x2 = [(k // 2, k % 2) for k in range(4)]

ROLE_OBJECTS = {
    0x001: (0xB0, COLMAJ_2x4), 0x003: (0xB0, COLMAJ_2x4),
    0x002: (0xB2, COLMAJ_2x4), 0x004: (0xB2, COLMAJ_2x4),
    0x061: (0xB3, ROWMAJ_4x2), 0x063: (0xB3, ROWMAJ_4x2),
    0x062: (0xB1, ROWMAJ_4x2), 0x064: (0xB1, ROWMAJ_4x2),
    # concave: NW SW NE SE (top), then bottom $108-$10B
    0x100: (0xB8, COLMAJ_4x4), 0x101: (0xBA, COLMAJ_4x4),
    0x102: (0xB9, COLMAJ_4x4), 0x103: (0xBB, COLMAJ_4x4),
    0x108: (0xB8, COLMAJ_4x4), 0x109: (0xBA, COLMAJ_4x4),
    0x10A: (0xB9, COLMAJ_4x4), 0x10B: (0xBB, COLMAJ_4x4),
    # convex (inner) corners, top $104-$107
    0x104: (0xB7, COLMAJ_4x4), 0x105: (0xB5, COLMAJ_4x4),
    0x106: (0xB6, COLMAJ_4x4), 0x107: (0xB4, COLMAJ_4x4),
}

EXTRA_ROLE_OBJECTS = {
    0x10C: (0xB7, COLMAJ_4x4), 0x10D: (0xB5, COLMAJ_4x4),
    0x10E: (0xB6, COLMAJ_4x4), 0x10F: (0xB4, COLMAJ_4x4),
    # deep walls N S W E -> second GBC wall set (38 top, 39 right, 3A bottom, 3B left)
    0x007: (0x38, COLMAJ_2x2), 0x008: (0x3A, COLMAJ_2x2),
    0x067: (0x3B, COLMAJ_2x2), 0x068: (0x39, COLMAJ_2x2),
    # deep corners NW SW NE SE
    0x118: (0xB8, COLMAJ_2x2), 0x119: (0xBA, COLMAJ_2x2),
    0x11A: (0xB9, COLMAJ_2x2), 0x11B: (0xBB, COLMAJ_2x2),
    # layered stairs -> GBC stair stripes
    0x130: (0x50, COLMAJ_4x4), 0x131: (0x50, COLMAJ_4x4),
    0xF9C: (0x50, COLMAJ_4x4), 0xF9D: (0x50, COLMAJ_4x4),
}

FILL_OBJECTS = {0x0A0: 0xA9, 0x0A1: 0xA9, 0x0A2: 0xA9, 0x0A3: 0xA9}
DIAGONAL_OBJECTS = range(0x009, 0x015)
DIAGONAL_STYLES = {
    "slope45": None,  # synthesized 45-degree GBC stone aligned to Q-OOS-21 single-course walls ($080/$081/$09A/$09B)
    "wall": [(0xA9, 0, 0), (0xB0, 0, 0), (0xB0, 0, 1), (0xB0, 0, 0), (0xB0, 0, 1)],
    "fill": [(0xA9, 0, 0), (0xA8, 0, 0), (0xA8, 0, 0), (0xA8, 0, 0), (0xB0, 0, 1)],
}
DEEP_STYLES = {
    "second": {},
    "main": {
        0x007: (0xB0, COLMAJ_2x2), 0x008: (0xB2, COLMAJ_2x2),
        0x067: (0xB3, COLMAJ_2x2), 0x068: (0xB1, COLMAJ_2x2),
    },
}
STAIR_STYLES = {
    "stripes": {},
    "icons": {
        0x130: (0x44, COLMAJ_4x4), 0x131: (0x44, COLMAJ_4x4),
        0xF9C: (0x45, COLMAJ_4x4), 0xF9D: (0x45, COLMAJ_4x4),
    },
}
FLOOR_META = 0xA0
FLOOR_SHAPE = ROWMAJ_4x2
DEFAULT_SKIP_FLOORS = (0xB, 0xC, 0xE, 0xF)


def parse_int(value: int | str) -> int:
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if text.startswith("$"):
        return int(text[1:], 16)
    return int(text, 0)


def parse_room_id(value: str) -> int:
    text = value.strip()
    if text.startswith("$"):
        return int(text[1:], 16)
    if text.lower().startswith("0x"):
        return int(text, 16)
    return int(text, 16)


def canonical_styles_sha256(raw_config: dict) -> str:
    payload = json.dumps(raw_config, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def load_styles_config(path: Path = DEFAULT_STYLES) -> tuple[dict, dict, list[dict], str]:
    """Load and validate styles.json. Returns (raw_config, defaults, normalized_styles, sha256)."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("schema_version") != 1:
        raise ValueError(f"{path}: unsupported schema_version {raw.get('schema_version')!r}")
    defaults_raw = raw.get("defaults", {})
    defaults = {
        "diagonal": defaults_raw.get("diagonal", "wall"),
        "deep": defaults_raw.get("deep", "second"),
        "stairs": defaults_raw.get("stairs", "stripes"),
        "floor_meta": parse_int(defaults_raw.get("floor_meta", FLOOR_META)),
        "skip_floors": [parse_int(v) for v in defaults_raw.get("skip_floors", DEFAULT_SKIP_FLOORS)],
        "skip_unchanged_sheets": bool(defaults_raw.get("skip_unchanged_sheets", True)),
    }
    if defaults["diagonal"] not in DIAGONAL_STYLES:
        raise ValueError(f"{path}: invalid default diagonal style {defaults['diagonal']!r}")
    if defaults["deep"] not in DEEP_STYLES:
        raise ValueError(f"{path}: invalid default deep style {defaults['deep']!r}")
    if defaults["stairs"] not in STAIR_STYLES:
        raise ValueError(f"{path}: invalid default stairs style {defaults['stairs']!r}")

    styles_raw = raw.get("styles")
    if not isinstance(styles_raw, list) or not styles_raw:
        raise ValueError(f"{path}: 'styles' must be a non-empty list")

    seen_names: set[str] = set()
    seen_rooms: dict[int, str] = {}
    styles: list[dict] = []
    for entry in styles_raw:
        name = entry.get("name")
        if not isinstance(name, str) or not name or not name.replace("_", "").isalnum():
            raise ValueError(f"{path}: invalid style name {name!r}")
        if name in seen_names:
            raise ValueError(f"{path}: duplicate style name {name!r}")
        seen_names.add(name)

        rooms = [parse_int(r) for r in entry.get("rooms", [])]
        more_rooms = [parse_int(r) for r in entry.get("more_rooms", [])]
        if not rooms:
            raise ValueError(f"{path}: style {name!r} must have at least one room in 'rooms'")
        for r in rooms + more_rooms:
            if not (0 <= r < gw.ROOM_COUNT):
                raise ValueError(f"{path}: style {name!r} room 0x{r:03X} out of range 0..0x{gw.ROOM_COUNT-1:03X}")
            if r in seen_rooms:
                raise ValueError(
                    f"{path}: duplicate room 0x{r:03X} in style {name!r} (already in {seen_rooms[r]!r})"
                )
            seen_rooms[r] = name

        donor = entry.get("donor", {})
        has_prebuilt = all(k in donor for k in ("png", "map", "pal"))
        has_disasm = bool(donor.get("disasm"))
        has_png_grid = bool(donor.get("png_grid"))
        has_custom = bool(donor.get("custom"))
        if not isinstance(donor, dict) or not (has_prebuilt or has_disasm or has_png_grid or has_custom):
            raise ValueError(
                f"{path}: style {name!r} donor must specify png/map/pal, disasm, png_grid, and/or custom"
            )
        if has_custom and donor["custom"] not in custom_styles.CUSTOM_BUILDERS:
            raise ValueError(
                f"{path}: style {name!r} references unknown custom builder {donor['custom']!r}"
            )
        if has_png_grid:
            pg = donor["png_grid"]
            if not isinstance(pg, dict) or "png" not in pg or "kit_origin" not in pg or "wall_rgb4" not in pg:
                raise ValueError(f"{path}: style {name!r} png_grid requires png, kit_origin, and wall_rgb4")
            if len(pg["kit_origin"]) != 2 or len(pg["wall_rgb4"]) != 4:
                raise ValueError(f"{path}: style {name!r} png_grid invalid kit_origin or wall_rgb4")

        row_pal = {}
        for k, v in entry.get("row_pal", {}).items():
            rk, rv = parse_int(k), parse_int(v)
            if not (2 <= rk <= 7):
                raise ValueError(f"{path}: style {name!r} row_pal key {rk} must be in 2..7")
            row_pal[rk] = rv

        extra_pal = {}
        for k, cols in entry.get("extra_pal", {}).items():
            ek = parse_int(k)
            if ek < 8 or len(cols) != 4:
                raise ValueError(f"{path}: style {name!r} extra_pal {k} must have id>=8 and 4 RGB tuples")
            parsed_cols = []
            for c in cols:
                if len(c) != 3 or any(not (0 <= int(ch) <= 31) for ch in c):
                    raise ValueError(f"{path}: style {name!r} extra_pal {k} invalid 5-bit RGB {c!r}")
                parsed_cols.append((int(c[0]), int(c[1]), int(c[2])))
            extra_pal[ek] = parsed_cols

        accent = {}
        for k, v in entry.get("accent", {}).items():
            ak, av = parse_int(k), parse_int(v)
            if not (2 <= ak <= 7):
                raise ValueError(f"{path}: style {name!r} accent row {ak} must be in 2..7")
            accent[ak] = av

        accent_floors = {}
        for obj_k, spec in entry.get("accent_floors", {}).items():
            obj_id = parse_int(obj_k)
            meta = parse_int(spec["meta"])
            shades = {parse_int(sk): parse_int(sv) for sk, sv in spec["shades"].items()}
            accent_floors[obj_id] = (meta, shades)

        inlays = []
        for inl in entry.get("inlays", []):
            inlays.append({
                "object": parse_int(inl["object"]),
                "blocks": parse_int(inl["blocks"]),
                "under": parse_int(inl["under"]),
                "keep": {parse_int(sk): parse_int(sv) for sk, sv in inl["keep"].items()},
            })

        triforce_gold_rgb = None
        if "triforce_gold_rgb" in entry:
            tg = entry["triforce_gold_rgb"]
            if len(tg) != 3 or any(not (0 <= int(ch) <= 255) for ch in tg):
                raise ValueError(f"{path}: style {name!r} invalid triforce_gold_rgb {tg!r}")
            triforce_gold_rgb = (int(tg[0]), int(tg[1]), int(tg[2]))

        accent_half = str(entry.get("accent_half", "both"))
        if accent_half not in ("both", "low", "high"):
            raise ValueError(f"{path}: style {name!r} invalid accent_half {accent_half!r}")

        diag_face_row = None
        if "diag_face_row" in entry:
            diag_face_row = parse_int(entry["diag_face_row"])
            if diag_face_row not in accent or diag_face_row not in row_pal:
                raise ValueError(
                    f"{path}: style {name!r} diag_face_row {diag_face_row} needs explicit row_pal and accent entries"
                )
            if triforce_gold_rgb is not None or accent_half != "both":
                raise ValueError(f"{path}: style {name!r} diag_face_row needs plain accents (accent_half both, no gold)")

        palette_rows = None
        if "palette_rows" in entry:
            palette_rows = {}
            for rk_s, rspec in entry["palette_rows"].items():
                rk = parse_int(rk_s)
                if not (2 <= rk <= 7):
                    raise ValueError(f"{path}: style {name!r} palette_rows key {rk} must be in 2..7")
                parsed_row = {}
                for part in ("lo_pri", "lo_acc", "hi_pri", "hi_acc"):
                    triples = rspec.get(part)
                    if not isinstance(triples, list) or len(triples) != 3:
                        raise ValueError(f"{path}: style {name!r} palette_rows[{rk}].{part} needs 3 RGB triples")
                    parsed_row[part] = [tuple(int(ch) for ch in c) for c in triples]
                palette_rows[rk] = parsed_row

        accent_remap_tiles = {}
        for sh_hex, tids in entry.get("accent_remap_tiles", {}).items():
            accent_remap_tiles[int(sh_hex, 16)] = [int(t) for t in tids]

        norm = {
            "name": name,
            "notes": entry.get("notes", ""),
            "donor": donor,
            "rooms": rooms,
            "more_rooms": more_rooms,
            "more_rooms_palette_only": bool(entry.get("more_rooms_palette_only", False)),
            "floor_meta": parse_int(entry["floor_meta"]) if "floor_meta" in entry else defaults["floor_meta"],
            "skip_floors": [parse_int(v) for v in entry.get("skip_floors", defaults["skip_floors"])],
            "row_pal": row_pal,
            "extra_pal": extra_pal,
            "accent": accent,
            "accent_half": accent_half,
            "accent_floors": accent_floors,
            "inlays": inlays,
            "posterize_like": parse_int(entry["posterize_like"]) if "posterize_like" in entry else None,
            "triforce_gold_rgb": triforce_gold_rgb,
            "diag_face_row": diag_face_row,
            "palette_rows": palette_rows,
            "accent_remap_tiles": accent_remap_tiles,
            "rupee_5c_accent": bool(entry.get("rupee_5c_accent", False)),
        }
        styles.append(norm)

    return raw, defaults, styles, canonical_styles_sha256(raw)


def object_words(rom: bytes, obj: int, n: int) -> list[int]:
    """First n tile words of an object. Subtype 3 ($F80-$FFF) uses the
    offset table at $01:84F0, which gen_wall_profiles does not read."""
    if obj >= 0xF80:
        pc = gw.OBJ_TABLE_PC + gw.rom_word(rom, 0x84F0 + (obj - 0xF80) * 2)
        return [gw.rom_word(rom, pc + 2 * k) for k in range(n)]
    return gw.class_words(rom, rom, obj)[:n]


def _collect_accent_chars(rom: bytes, rooms: list[int], acc_rows: set[int]) -> set[int]:
    """Return char IDs drawn on an accented palette row inside `rooms` (objects + floors)."""
    table = gw.room_object_table(rom, rooms)
    seen_objs: set[int] = set()
    chars: set[int] = set()
    for r in rooms:
        p = gw.snes_pc(table + 3 * r)
        pc = gw.snes_pc(int.from_bytes(rom[p:p + 3], "little"))
        b = rom[pc]
        for f in (b >> 4, b & 0xF):
            for k in range(8):
                w = gw.rom_word(rom, gw.OBJ_TABLE_PC + f * 16 + 2 * k)
                if ((w >> 10) & 7) in acc_rows:
                    chars.add(w & 0x3FF)
        pos = pc + 2
        layer = 0
        while layer < 3:
            b0, b1 = rom[pos], rom[pos + 1]
            if b0 == 0xFF and b1 == 0xFF:
                pos += 2
                layer += 1
                continue
            if b0 == 0xF0 and b1 == 0xFF:
                pos += 2
                while not (rom[pos] == 0xFF and rom[pos + 1] == 0xFF):
                    pos += 2
                pos += 2
                layer += 1
                continue
            b2 = rom[pos + 2]
            pos += 3
            if b0 >= 0xFC:
                oid = 0x100 + (b2 & 0x3F)
            elif b2 >= 0xF8:
                oid = 0xF80 | ((b2 & 7) << 4) | ((b1 & 3) << 2) | (b0 & 3)
            else:
                oid = b2
            seen_objs.add(oid)
    for oid in seen_objs:
        try:
            ws = gw.class_words(rom, rom, oid) if oid < 0xF80 else object_words(rom, oid, 24)
        except Exception:
            continue
        for w in ws:
            if ((w >> 10) & 7) in acc_rows and (w & 0x3FF) < 0x1B0:
                chars.add(w & 0x3FF)
    return chars


# Verified absent across all ROM object definitions ($000-$13F, $F80-$FFF), floors, door tables, and wall_profiles.
GLOBALLY_UNUSED_SLOT0_4 = frozenset({
    0x00E, 0x00F, 0x01E, 0x01F, 0x022, 0x023, 0x028, 0x029,
    0x02A, 0x02B, 0x032, 0x033, 0x038, 0x039, 0x03A, 0x03B,
    0x10B, 0x10D, 0x10E, 0x11B, 0x12E, 0x12F, 0x13E, 0x13F,
})


def c5(c):
    return (c[0] * 255 // 31, c[1] * 255 // 31, c[2] * 255 // 31)


def lum(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _parse_disasm_palette(pal_file: Path, label: str) -> dict[int, list[tuple[int, int, int]]]:
    txt = pal_file.read_text(encoding="utf-8")
    anchor = label + ":"
    if anchor not in txt:
        raise ValueError(f"Palette label {label!r} not found in {pal_file}")
    cols: list[tuple[int, int, int]] = []
    for ln in txt[txt.index(anchor):].splitlines()[1:]:
        stripped = ln.strip()
        if stripped.startswith("m_RGB16"):
            parts = stripped.split()
            cols.append(tuple(int(p.lstrip("$"), 16) for p in parts[1:4]))
            if len(cols) == 24:
                break
    if len(cols) != 24:
        raise ValueError(f"Palette label {label!r} yielded {len(cols)} colors (expected 24)")
    return {2 + i: cols[i * 4:i * 4 + 4] for i in range(6)}


def _rgb8_to_5(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    return (round(rgb[0] * 31 / 255), round(rgb[1] * 31 / 255), round(rgb[2] * 31 / 255))


def _nearest_shade(rgb: tuple[int, int, int], palette_rgb: list[tuple[int, int, int]]) -> int:
    best_i, best_d = 0, 10**9
    for i, p in enumerate(palette_rgb):
        d = (rgb[0] - p[0]) ** 2 * 3 + (rgb[1] - p[1]) ** 2 * 6 + (rgb[2] - p[2]) ** 2 * 2
        if d < best_d:
            best_d = d
            best_i = i
    return best_i


def _quantize_tile_by_luma(img, tx: int, ty: int) -> list[list[int]]:
    crop = img.crop((tx * 16, ty * 16, (tx + 1) * 16, (ty + 1) * 16)).convert("RGB")
    px = crop.load()
    uniq = sorted({px[x, y] for y in range(16) for x in range(16)}, key=lambda c: -lum(c))
    if len(uniq) <= 4:
        if len(uniq) == 1:
            lut = {uniq[0]: 1}
        elif len(uniq) == 2:
            lut = {uniq[0]: 0, uniq[1]: 3}
        elif len(uniq) == 3:
            lut = {uniq[0]: 0, uniq[1]: 1, uniq[2]: 2}
        else:
            lut = {c: i for i, c in enumerate(uniq)}
        return [[lut[px[x, y]] for x in range(16)] for y in range(16)]
    mn, mx = lum(uniq[-1]), lum(uniq[0])
    span = max(1.0, mx - mn)
    out = []
    for y in range(16):
        row = []
        for x in range(16):
            norm = (mx - lum(px[x, y])) / span
            row.append(min(3, int(norm * 3.999)))
        out.append(row)
    return out


class Donor:
    def __init__(
        self,
        donor_root: Path | None,
        disasm_root: Path | None,
        style: dict,
        sodacoma_root: Path | None = None,
    ):
        from PIL import Image

        spec = style["donor"]
        self._png_grid_tiles: dict[int, tuple[list[list[int]], int]] | None = None
        use_prebuilt = (
            donor_root is not None
            and all(k in spec for k in ("png", "map", "pal"))
            and (donor_root / spec["png"]).is_file()
            and (donor_root / spec["map"]).is_file()
            and (donor_root / spec["pal"]).is_file()
        )
        if "png_grid" in spec:
            pg = spec["png_grid"]
            png_rel = Path(pg["png"])
            png_path = png_rel if png_rel.is_absolute() else (
                (sodacoma_root / png_rel) if sodacoma_root is not None else (DEFAULT_SODACOMA / png_rel)
            )
            if not png_path.is_file():
                raise FileNotFoundError(
                    f"Style {style['name']!r} requires --sodacoma PNG asset (not found: {png_path})"
                )
            im = Image.open(png_path).convert("RGBA")
            ox, oy = int(pg["kit_origin"][0]), int(pg["kit_origin"][1])
            wall_rgb4 = [tuple(int(ch) for ch in c) for c in pg["wall_rgb4"]]
            wall_pal_rgb4 = [tuple(int(ch) for ch in c) for c in pg.get("wall_pal_rgb4", wall_rgb4)]
            floor_rgb4 = [tuple(int(ch) for ch in c) for c in pg.get("floor_pal_rgb4", wall_pal_rgb4)]
            trim_rgb4 = [tuple(int(ch) for ch in c) for c in pg.get("trim_pal_rgb4", floor_rgb4)]
            void_rgb4 = [tuple(int(ch) for ch in c) for c in pg.get("void_pal_rgb4", wall_pal_rgb4)]
            w5 = [_rgb8_to_5(c) for c in wall_pal_rgb4]
            f5 = [_rgb8_to_5(c) for c in floor_rgb4]
            t5 = [_rgb8_to_5(c) for c in trim_rgb4]
            v5 = [_rgb8_to_5(c) for c in void_rgb4]
            self.pal = {2: w5, 3: w5, 4: f5, 5: t5, 6: v5, 7: w5}
            if "accent_pal_rgb4" in pg:
                self.pal[7] = [_rgb8_to_5(tuple(int(ch) for ch in c)) for c in pg["accent_pal_rgb4"]]

            def tile_from_kit(dx: int, dy: int, pal_id: int = 3):
                crop = im.crop(((ox + dx) * 16, (oy + dy) * 16,
                                (ox + dx + 1) * 16, (oy + dy + 1) * 16)).convert("RGB")
                px = crop.load()
                return [[_nearest_shade(px[x, y], wall_rgb4) for x in range(16)] for y in range(16)], pal_id

            def tile_abs(tx: int, ty: int, pal_id: int = 4, by_luma: bool = False, remap=None):
                if by_luma:
                    grid = _quantize_tile_by_luma(im, tx, ty)
                else:
                    crop = im.crop((tx * 16, ty * 16, (tx + 1) * 16, (ty + 1) * 16)).convert("RGB")
                    px = crop.load()
                    grid = [[_nearest_shade(px[x, y], wall_rgb4) for x in range(16)] for y in range(16)]
                if remap:
                    grid = [[remap.get(v, v) for v in r] for r in grid]
                return grid, pal_id

            floor_by_luma = bool(pg.get("floor_by_luma", False))
            floor_remap = {int(k): int(v) for k, v in pg.get("floor_shade_remap", {}).items()} or None
            stairs_tx, stairs_ty = pg.get("stairs_tile", [6, 5])

            cx, cy = (int(pg["convex_origin"][0]), int(pg["convex_origin"][1])) if "convex_origin" in pg else (ox + 3, oy)
            tiles: dict[int, tuple[list[list[int]], int]] = {
                0xB0: tile_from_kit(1, 0, 3),
                0xB1: tile_from_kit(2, 1, 3),
                0xB2: tile_from_kit(1, 2, 3),
                0xB3: tile_from_kit(0, 1, 3),
                0xB8: tile_from_kit(0, 0, 3),
                0xB9: tile_from_kit(2, 0, 3),
                0xBA: tile_from_kit(0, 2, 3),
                0xBB: tile_from_kit(2, 2, 3),
                # Verified convex inner corner orientation vs Bank $01 $104-$107
                0xB7: tile_abs(cx + 1, cy + 1, 3),
                0xB5: tile_abs(cx + 1, cy + 0, 3),
                0xB6: tile_abs(cx + 0, cy + 1, 3),
                0xB4: tile_abs(cx + 0, cy + 0, 3),
                0x38: tile_from_kit(1, 0, 3),
                0x39: tile_from_kit(2, 1, 3),
                0x3A: tile_from_kit(1, 2, 3),
                0x3B: tile_from_kit(0, 1, 3),
                0xA8: ([[2] * 16 for _ in range(16)], 3),
                0xA9: ([[3] * 16 for _ in range(16)], 3),
                0x50: tile_abs(int(stairs_tx), int(stairs_ty), 3, by_luma=True),
            }
            if "floor_tile" in pg:
                fx, fy = int(pg["floor_tile"][0]), int(pg["floor_tile"][1])
                tiles[0xA0] = tile_abs(fx, fy, 4, by_luma=floor_by_luma, remap=floor_remap)
            else:
                tiles[0xA0] = tile_from_kit(1, 1, 4)
            if "throne_tile" in pg:
                tx, ty = int(pg["throne_tile"][0]), int(pg["throne_tile"][1])
                tiles[0xA1] = tile_abs(tx, ty, 4, by_luma=floor_by_luma, remap=floor_remap)
            else:
                tiles[0xA1] = tiles[0xA0]
            if "accent_tile" in pg:
                ax, ay = int(pg["accent_tile"][0]), int(pg["accent_tile"][1])
                tiles[0xA2] = tile_abs(ax, ay, 4, by_luma=bool(pg.get("accent_by_luma", False)))
            else:
                tiles[0xA2] = tiles[0xA1]
            self._png_grid_tiles = tiles
            self.vram = []
            self.maps = b""
        elif use_prebuilt:
            im = Image.open(donor_root / spec["png"])
            px = im.load()
            self.vram = [
                [[px[(i % 16) * 8 + x, (i // 16) * 8 + y] & 3 for x in range(8)] for y in range(8)]
                for i in range(256)
            ]
            self.maps = (donor_root / spec["map"]).read_bytes()
            vals = [
                tuple(int(v, 16) for v in ln.split())
                for ln in (donor_root / spec["pal"]).read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            self.pal = {2 + i: vals[i * 4:i * 4 + 4] for i in range(6)}
        elif "disasm" in spec:
            if disasm_root is None or not disasm_root.is_dir():
                raise FileNotFoundError(
                    f"Style {style['name']!r} requires --oracles-disasm directory (not found: {disasm_root})"
                )
            dspec = spec["disasm"]
            game = dspec["game"]
            gfx_dir = disasm_root / f"gfx_compressible/{game}"
            self.vram = [[[0] * 8 for _ in range(8)] for _ in range(256)]
            for item in dspec["gfx"]:
                im = Image.open(gfx_dir / f"{item['file']}.png")
                px = im.load()
                w, h = im.size
                chars = [
                    [[px[cx * 8 + x, cy * 8 + y] & 3 for x in range(8)] for y in range(8)]
                    for cy in range(h // 8)
                    for cx in range(w // 8)
                ]
                count = parse_int(item["count"]) if "count" in item else len(chars)
                base = (parse_int(item["addr"]) - 0x8800) // 16
                for idx in range(min(count, len(chars))):
                    if 0 <= base + idx < 256:
                        self.vram[base + idx] = chars[idx]
            layout_path = disasm_root / f"tileset_layouts/{game}/tilesetMappings{dspec['layout']}.bin"
            self.maps = layout_path.read_bytes()
            pal_path = disasm_root / f"data/{game}/paletteData.s"
            self.pal = _parse_disasm_palette(pal_path, dspec["palette_label"])
        else:
            raise FileNotFoundError(
                f"Style {style['name']!r} donor assets missing under {donor_root} and no 'disasm'/'png_grid' recipe"
            )
        self.pal.update(style.get("extra_pal", {}))

    def char(self, i: int):
        return self.vram[i]

    def quadrant(self, meta: int, qx: int, qy: int):
        """8x8 shade grid (GBC colour 0-3) and GBC palette of a metatile quadrant."""
        if self._png_grid_tiles is not None:
            g16, pal_id = self._png_grid_tiles[meta]
            x0, y0 = qx * 8, qy * 8
            return [row[x0:x0 + 8] for row in g16[y0:y0 + 8]], pal_id
        e = self.maps[meta * 8:meta * 8 + 8]
        k = qy * 2 + qx
        t, a = e[k], e[4 + k]
        g = self.char(t ^ 0x80)
        if a & 0x20:
            g = [r[::-1] for r in g]
        if a & 0x40:
            g = g[::-1]
        return g, (a & 7) if (a & 7) >= 2 else 2


def synthesize_slope45_diagonals(donor: Donor) -> list[list[list[int]]]:
    """Build 4 crisp 8x8 diagonal wall tiles ($080, $081, $09A, $09B) aligned pixel-for-pixel
    to Q-OOS-21 single-course 16px straight walls ($001/$002/$061/$062).

    For a NW 45-degree slope ($009/$00D/$011, stepped dx=+8, dy=-8), pixel (x, y) in tile
    row in {0..3} has exact perpendicular distance d = 8*row + x + y from outer void:
      d <= 14: pure void (meets row 0 / col 0 $3C15 void with zero jagged outer teeth)
      d == 15..30: 16-unit 45-degree beveled GBC stone matching donor's 0xB0 vertical tones
      d >= 31: soft inner shadow trim meeting row 3 / col 3 walkable floor
    Tangent u = (x - y - 8*row) & 15 is 100% continuous across adjacent diagonal columns.
    """
    q00, wall_pal = donor.quadrant(0xB0, 0, 0)
    q10, _ = donor.quadrant(0xB0, 1, 0)
    q01, _ = donor.quadrant(0xB0, 0, 1)
    q11, _ = donor.quadrant(0xB0, 1, 1)
    wall16 = [q00[y] + q10[y] for y in range(8)] + [q01[y] + q11[y] for y in range(8)]

    # Rank donor wall palette indices brightest (0) -> darkest (3)
    cols = donor.pal[wall_pal]
    rank_to_idx = sorted(range(4), key=lambda k: -lum(c5(cols[k])))
    idx_to_rank = {idx: r for r, idx in enumerate(rank_to_idx)}

    row_prof = [
        Counter(idx_to_rank[v] for v in wall16[v_row]).most_common(1)[0][0]
        for v_row in range(16)
    ]

    tiles: list[list[list[int]]] = []
    for row in range(4):
        g = [[rank_to_idx[3]] * 8 for _ in range(8)]
        for y in range(8):
            for x in range(8):
                d = 8 * row + x + y
                u = (x - y - 8 * row) & 15
                if d <= 14:
                    r_sh = 3
                elif d == 15 or d == 30:
                    r_sh = 3
                elif d <= 17:
                    r_sh = 1 if u == 0 else 0
                elif d == 18:
                    r_sh = 2 if u == 0 else (0 if row_prof[3] == 0 else 1)
                elif d <= 26:
                    base = row_prof[d - 15]
                    seam_u = 0 if d < 22 else 8
                    if u == seam_u:
                        r_sh = min(3, max(2, base + 1))
                    elif u == ((seam_u + 1) & 15) and base >= 1:
                        r_sh = max(0, base - 1)
                    else:
                        r_sh = base
                elif d <= 29:
                    r_sh = 3 if (u == 8 and d == 29) else 2
                else:
                    r_sh = 2
                g[y][x] = rank_to_idx[r_sh]
        tiles.append(g)
    return tiles


BOTTOM_DIAGONAL = 0x015  # $015-$020 both-BG diagonals: chars $049/$04A/$04B/$09C/$0AB, cells j=3..7
FACE_RIM_END, FACE_FLOOR_T = 31, 63


def synthesize_slope45_face(donor: Donor, style: dict, slope_tiles: list[list[list[int]]]) -> list[list[list[int]]]:
    """Glyph values for the bottom-diagonal wall face ($049/$04A/$04B/$09C/$0AB), drawn in
    the style's diag_face_row palette row (an accent row holding the wall AND floor colours).

    A bottom diagonal sits 3 cells inside the slope45 top diagonal; in the unflipped $015 frame
    its cells are j = 3..7 of the shared column and pixel (x, y) of cell j has perpendicular
    distance T = 8*j + x + y from the void (same frame as synthesize_slope45_diagonals).
      T <= 30: slope45 rim (cell j=3 only; it overdraws the top's $09B there)
      T 31..62: the straight west wall ($061, donor meta $B3) rock lane, sheared 1 px per row
      T == 63: one dark floor-shadow line, then plain floor.
    Wall pixels use accent values 4..6 (or a floor shade of the same colour, e.g. black), so the
    wall-to-floor edge needs no shared-colour seam.
    """
    row = style["diag_face_row"]
    face_pal = style["row_pal"][row]
    acc = sorted(donor.pal[style["accent"][row]][:3], key=lambda c: -lum(c5(c)))
    base = donor.pal[face_pal]
    _, wall_pal = donor.quadrant(0xB0, 0, 0)

    def wall_val(k: int) -> int:
        col = donor.pal[wall_pal][k]
        if col in acc:
            return 4 + acc.index(col)
        if col in base:
            return base.index(col)
        raise ValueError(f"style {style['name']!r}: wall colour {col} missing from diag_face_row {row}")

    meta = ROLE_OBJECTS[0x061][0]
    (q0, p0), (q1, p1) = donor.quadrant(meta, 0, 0), donor.quadrant(meta, 1, 0)
    if p0 != wall_pal or p1 != wall_pal:
        raise ValueError(f"style {style['name']!r}: west wall meta ${meta:02X} is not in the slope45 wall palette")
    lane = [q0[y] + q1[y] for y in range(8)]
    floor_meta_pal = donor.quadrant(style["floor_meta"], 0, 0)[1]
    if floor_meta_pal != face_pal:
        raise ValueError(f"style {style['name']!r}: diag_face_row {row} base palette is not the floor palette")
    by_lum = sorted(range(4), key=lambda k: -lum(c5(base[k])))
    floor, shadow = by_lum[0], by_lum[2]

    tiles = []
    for j in range(3, 8):
        g = [[0] * 8 for _ in range(8)]
        for y in range(8):
            for x in range(8):
                d = 8 * j + x + y
                if d < FACE_RIM_END:
                    g[y][x] = wall_val(slope_tiles[3][y][x])
                elif d < FACE_FLOOR_T:
                    g[y][x] = wall_val(lane[y][(d - FACE_RIM_END) % 16])
                else:
                    g[y][x] = shadow if d == FACE_FLOOR_T else floor
        tiles.append(g)
    return tiles


_ANIM_PNG_CACHE: dict[tuple[Path, str, int], list[list[list[int]]]] = {}


def _anim_png_tiles(disasm_root: Path | None, game: str, idx: int) -> list[list[list[int]]] | None:
    """Load 4-shade (0=brightest..3=darkest) 8x8 tiles from oracles-disasm gfx_animations_<idx>.png."""
    if disasm_root is None:
        return None
    key = (disasm_root, game, idx)
    if key in _ANIM_PNG_CACHE:
        return _ANIM_PNG_CACHE[key]
    p = disasm_root / f"gfx/{game}/gfx_animations_{idx}.png"
    if not p.is_file():
        return None
    from PIL import Image

    im = Image.open(p).convert("RGB")
    px = im.load()
    cols, rows = im.width // 8, im.height // 8
    tiles: list[list[list[int]]] = []
    for tr in range(rows):
        for tc in range(cols):
            g = []
            for y in range(8):
                row = []
                for x in range(8):
                    r, _, _ = px[tc * 8 + x, tr * 8 + y]
                    row.append(min(3, max(0, (255 - r + 42) // 85)))
                g.append(row)
            tiles.append(g)
    _ANIM_PNG_CACHE[key] = tiles
    return tiles


def _donor_meta_16(donor: Donor, meta: int) -> tuple[list[list[int]], int]:
    """Reassemble a 16x16 donor metatile from its 4 quadrants."""
    q00, p0 = donor.quadrant(meta, 0, 0)
    q10, _ = donor.quadrant(meta, 1, 0)
    q01, _ = donor.quadrant(meta, 0, 1)
    q11, _ = donor.quadrant(meta, 1, 1)
    return [q00[y] + q10[y] for y in range(8)] + [q01[y] + q11[y] for y in range(8)], p0


def _tile_subgrid(g: list[list[int]], x0: int, y0: int) -> list[list[int]]:
    return [[g[y0 + y][x0 + x] for x in range(8)] for y in range(8)]


def _flip_h(g: list[list[int]]) -> list[list[int]]:
    return [row[::-1] for row in g]


def _rot90_cw(g: list[list[int]]) -> list[list[int]]:
    h, w = len(g), len(g[0])
    return [[g[h - 1 - x][y] for x in range(h)] for y in range(w)]


def _paint_rows(canvas: list[list[int]], sprite: list[str], x_off: int, y_off: int, cmap: dict[str, int]) -> None:
    for dy, ln in enumerate(sprite):
        yy = y_off + dy
        if not (0 <= yy < len(canvas)):
            continue
        for dx, ch in enumerate(ln):
            xx = x_off + dx
            if 0 <= xx < len(canvas[0]) and ch in cmap:
                canvas[yy][xx] = cmap[ch]


def _torch_pair_vertical(frame: int, variant: str) -> tuple[list[list[int]], list[list[int]]]:
    """8x16 left-half GBC torch ($1C0/$1C1 brazier or $1C2/$1C3 sconce) for H-mirrored 16x16 placement.

    ALTTP objects $120 ($1C0 top, $1C1 bottom) and $03D ($1C2 top, $1C3 bottom)
    draw left tile + H-flipped left tile side by side with no BG1 floor behind them,
    so outer pixels use mid/dark stone (1/2) rather than transparent 0.
    """
    cmap = {str(i): i for i in range(7)}
    if variant == "brazier":
        top_frames = [
            [
                "11111113",
                "11111134",
                "11111354",
                "11113654",
                "11113644",
                "11113544",
                "11303655",
                "13013365",
            ],
            [
                "11111134",
                "11111354",
                "11113644",
                "11136544",
                "11135444",
                "11136544",
                "11303654",
                "13013365",
            ],
            [
                "11111111",
                "11111133",
                "11111354",
                "11113644",
                "11136544",
                "11136444",
                "11303655",
                "13013365",
            ],
        ]
        bot_rows = [
            "13000000",
            "13111111",
            "11322222",
            "11132222",
            "11131111",
            "11300011",
            "11322222",
            "11333333",
        ]
    else:
        top_frames = [
            [
                "22222233",
                "22222353",
                "22223644",
                "22236544",
                "22235444",
                "22236544",
                "22313655",
                "23013365",
            ],
            [
                "22222234",
                "22222354",
                "22223644",
                "22236544",
                "22235444",
                "22236544",
                "22313654",
                "23013365",
            ],
            [
                "22222222",
                "22222233",
                "22223543",
                "22223644",
                "22236544",
                "22236444",
                "22313655",
                "23013365",
            ],
        ]
        bot_rows = [
            "23000000",
            "23111111",
            "22322222",
            "22231111",
            "22223122",
            "22223011",
            "22223222",
            "22223333",
        ]
    top = [[1] * 8 for _ in range(8)]
    bot = [[1] * 8 for _ in range(8)]
    _paint_rows(top, top_frames[frame % 3], 0, 0, cmap)
    _paint_rows(bot, bot_rows, 0, 0, cmap)
    return top, bot


def _draw_door_lock_face(kind: str, shades: tuple[int, int, int, int] = (0, 1, 2, 3)) -> list[list[int]]:
    """Build left 16px (x=0..15 of 32px symmetric door) inner lock/shutter face (2 cols x 2 rows = 16x16; col1 is 8px->center seam)."""
    s0, s1, s2, s3 = shades
    canvas = [[s2] * 16 for _ in range(16)]
    # Left 8px (`col 0`: outer door jamb column)
    for y in range(16):
        canvas[y][0] = s3
        canvas[y][1] = s2
        canvas[y][2] = s1
        canvas[y][3] = s0
        canvas[y][4] = s1
        canvas[y][5] = s2
        canvas[y][6] = s3
        canvas[y][7] = s3
        if y % 4 == 0:
            canvas[y][2] = s0
            canvas[y][3] = s0
            canvas[y][4] = s2
    # Right 8px (`col 1`: left half of 16px center panel; mirrored to `col 2` right half)
    if kind == "key":
        # GBC keyhole slab modeled after Seasons/Ages metatile $70
        rows = [
            "33333333",
            "30000000",
            "30111111",
            "30112233",
            "30112333",
            "30112333",
            "30112233",
            "30111233",
            "30111233",
            "30112333",
            "30112333",
            "30112333",
            "30112222",
            "31222222",
            "32222222",
            "33333333",
        ]
    elif kind == "boss":
        # GBC ornate horned skull boss-key door modeled after Seasons/Ages metatile $74
        rows = [
            "33333333",
            "30113330",
            "30123000",
            "31230033",
            "32300330",
            "32301330",
            "31301222",
            "30300110",
            "30230003",
            "31233003",
            "31123333",
            "30112223",
            "30011230",
            "31122222",
            "32222222",
            "33333333",
        ]
    else:  # "shutter" -> GBC barred shutter gate modeled after Seasons/Ages $78
        rows = [
            "33333333",
            "30000000",
            "30123012",
            "30123012",
            "33333333",
            "30123012",
            "30123012",
            "30123012",
            "30123012",
            "30123012",
            "30123012",
            "33333333",
            "30123012",
            "31233123",
            "32333233",
            "33333333",
        ]
    _paint_rows(canvas, rows, 8, 0, {"0": s0, "1": s1, "2": s2, "3": s3})
    return canvas


def build_door_glyphs(
    style: dict,
    donor: Donor,
    disasm_root: Path | None,
) -> dict[int, list[list[int]]]:
    """Generate authentic GBC door tiles in Slot 0, Slot 2, and Slot 5 without clobbering wall_profiles or house props."""
    sname = style["name"]
    is_house = sname in ("house", "windmill")
    glyphs: dict[int, list[list[int]]] = {}

    # Preserve void/pit black cleanly on EVERY style
    black_tile = [[3] * 8 for _ in range(8)]
    glyphs[0x013] = [r[:] for r in black_tile]  # pit black ($094/$0BA/$FC9)
    glyphs[0x015] = [r[:] for r in black_tile]  # ceiling black ($000/$060/$0C0)
    if not is_house:
        for ch in (0x140, 0x150, 0x160, 0x170, 0x141, 0x151, 0x161, 0x171):
            glyphs[ch] = [r[:] for r in black_tile]  # dungeon void ceiling/wall ($005/$006/$065/$066/$0C0)

    # Extract 16x16 donor wall bricks (0xB0 N, 0xB1 E, 0xB3 W)
    w_n, _ = _donor_meta_16(donor, 0xB0)
    w_w, _ = _donor_meta_16(donor, 0xB3)

    # Build crisp GBC N/S jamb pillar (8x24) from donor 0xB0 wall + GBC open-door frame
    # Note: Open door uses $088 (top jamb), $008 (mid jamb), $018 (bot jamb), $089 (top lintel)
    if donor._png_grid_tiles is None and 0x34 * 8 + 8 <= len(donor.maps):
        meta34, _ = _donor_meta_16(donor, 0x34)
        jamb_col_top = _tile_subgrid(meta34, 0, 0)
        jamb_col_bot = _tile_subgrid(meta34, 0, 8)
        lintel_top = _tile_subgrid(meta34, 8, 0)
    else:
        jamb_col_top = _tile_subgrid(w_n, 0, 0)
        jamb_col_bot = _tile_subgrid(w_n, 0, 8)
        lintel_top = _tile_subgrid(w_n, 8, 0)

    # Ensure outer edges meet room wall cleanly and right doorway edge has a crisp 1px black outline (`3`)
    ns_top_jamb = [r[:] for r in jamb_col_top]
    ns_mid_jamb = [r[:] for r in jamb_col_bot]
    ns_bot_jamb = [r[:] for r in jamb_col_bot]
    for y in range(8):
        ns_top_jamb[y][7] = 3
        ns_mid_jamb[y][7] = 3
        ns_bot_jamb[y][7] = 3
        ns_top_jamb[y][6] = 2 if y > 0 else 3
        ns_mid_jamb[y][6] = 1
        ns_bot_jamb[y][6] = 2 if y < 6 else 3
    for x in range(8):
        ns_top_jamb[0][x] = 3
        ns_bot_jamb[7][x] = 3
        ns_bot_jamb[6][x] = min(2, ns_bot_jamb[6][x])
    ns_lintel = [r[:] for r in lintel_top]
    for x in range(8):
        ns_lintel[0][x] = 3
        ns_lintel[6][x] = 2
        ns_lintel[7][x] = 3

    glyphs[0x088] = ns_top_jamb
    glyphs[0x089] = ns_lintel
    glyphs[0x008] = ns_mid_jamb
    glyphs[0x018] = ns_bot_jamb
    glyphs[0x02C] = [r[:] for r in ns_top_jamb]
    glyphs[0x02D] = [r[:] for r in ns_lintel]
    glyphs[0x00D] = [r[:] for r in ns_bot_jamb]

    # W/E Open door: col0=$08A(top)/$08B(mid), col1=$009, col2=$00A
    if donor._png_grid_tiles is None and 0x36 * 8 + 8 <= len(donor.maps):
        meta36, _ = _donor_meta_16(donor, 0x36)
        we_out_top = _tile_subgrid(meta36, 0, 0)
        we_mid_top = _tile_subgrid(meta36, 8, 0)
    else:
        we_out_top = _tile_subgrid(w_w, 0, 0)
        we_mid_top = _tile_subgrid(w_w, 8, 0)
    we_top_08a = [r[:] for r in we_out_top]
    we_mid_08b = [[3] * 8 for _ in range(8)]
    for x in range(8):
        we_top_08a[7][x] = 3
        we_top_08a[6][x] = 2 if x > 0 else 3
        we_mid_08b[0][x] = we_out_top[6][x] if x < 5 else 3
    we_009 = [r[:] for r in we_mid_top]
    for x in range(8):
        we_009[7][x] = 3
        we_009[6][x] = 2
    we_00a = [r[:] for r in we_009]
    for y in range(8):
        we_00a[y][7] = 3
    glyphs[0x08A] = we_top_08a
    glyphs[0x08B] = we_mid_08b
    glyphs[0x009] = we_009
    glyphs[0x00A] = we_00a
    glyphs[0x03C] = [r[:] for r in we_top_08a]
    glyphs[0x03D] = [r[:] for r in we_mid_08b]
    glyphs[0x01D] = [r[:] for r in we_00a]

    # Closed / Shutter / House Exit / Key / Boss Doors ($082/$083/$084/$085 + Slot 0)
    glyphs[0x082] = [r[:] for r in ns_top_jamb]
    glyphs[0x083] = [r[:] for r in ns_lintel]
    glyphs[0x084] = [r[:] for r in we_top_08a]
    glyphs[0x085] = [r[:] for r in we_mid_08b]

    if is_house:
        # SodaComa wooden/stone cottage doorway ($012 South/North Exit): warm doorway trim + open threshold
        w_b3 = _tile_subgrid(w_n, 0, 0)
        jamb_h = [r[:] for r in ns_mid_jamb]
        jamb_b = [r[:] for r in ns_bot_jamb]
        # Crisp wooden doorway slats & warm doormat opening for $025/$035
        plank = [[2 if y in (0, 7) else (0 if x in (1, 2) else 1) for x in range(8)] for y in range(8)]
        for y in range(8):
            plank[y][0] = 3
        mat = [[3 if y == 7 else (2 if x == 0 else (1 if (x + y) % 2 else 0)) for x in range(8)] for y in range(8)]
        for x in range(8):
            mat[0][x] = 3
        glyphs[0x024] = jamb_h
        glyphs[0x034] = jamb_b
        glyphs[0x025] = plank
        glyphs[0x035] = mat
        glyphs[0x026] = [r[:] for r in we_009]
        glyphs[0x036] = [r[:] for r in we_00a]
        glyphs[0x027] = _rot90_cw(plank)
        glyphs[0x037] = _rot90_cw(mat)
    else:
        shutter16 = _draw_door_lock_face("shutter")
        key16 = _draw_door_lock_face("key")
        boss16 = _draw_door_lock_face("boss")
        # Override inner key/shutter/boss panel from authentic Seasons/Ages metatile if available cleanly
        if donor._png_grid_tiles is None:
            for kind_name, meta_id, target_c in (("key", 0x70, key16), ("boss", 0x74, boss16), ("shutter", 0x78, shutter16)):
                if meta_id * 8 + 8 <= len(donor.maps):
                    m16, _ = _donor_meta_16(donor, meta_id)
                    # Donor metatile 0x70/0x74/0x78 is 16x16 symmetric; left half (x=0..7) goes cleanly into col1 (x=8..15)
                    for y in range(16):
                        for x in range(8):
                            target_c[y][8 + x] = m16[y][x]
        # N/S Shutter ($024/$034 jamb, $025/$035 barred gate)
        glyphs[0x024] = _tile_subgrid(shutter16, 0, 0)
        glyphs[0x034] = _tile_subgrid(shutter16, 0, 8)
        glyphs[0x025] = _tile_subgrid(shutter16, 8, 0)
        glyphs[0x035] = _tile_subgrid(shutter16, 8, 8)
        # N/S Small Key ($000/$010 jamb, $002/$012 keyhole)
        glyphs[0x000] = _tile_subgrid(key16, 0, 0)
        glyphs[0x010] = _tile_subgrid(key16, 0, 8)
        glyphs[0x002] = _tile_subgrid(key16, 8, 0)
        glyphs[0x012] = _tile_subgrid(key16, 8, 8)
        # N/S Big Key ($001/$011 horned boss lock, sharing $000/$010)
        glyphs[0x001] = _tile_subgrid(boss16, 8, 0)
        glyphs[0x011] = _tile_subgrid(boss16, 8, 8)
        # W/E Shutter ($026/$036 trim, $027/$037 gate) & Key ($003/$004 trim, $005/$006 keyhole)
        # In West door, row 1 is top half of opening (mirror V at center row 2), col1=mid, col2=inner
        glyphs[0x026] = [r[:] for r in we_009]
        glyphs[0x036] = [r[:] for r in we_00a]
        shut_w = _flip_h(_rot90_cw(_tile_subgrid(shutter16, 8, 0) + _tile_subgrid(shutter16, 8, 8)))
        glyphs[0x027] = _tile_subgrid(shut_w, 0, 0)
        glyphs[0x037] = _tile_subgrid(shut_w, 8, 0)
        glyphs[0x003] = [r[:] for r in we_009]
        glyphs[0x004] = [r[:] for r in we_00a]
        key_w = _flip_h(_rot90_cw(_tile_subgrid(key16, 8, 0) + _tile_subgrid(key16, 8, 8)))
        glyphs[0x005] = _tile_subgrid(key_w, 0, 0)
        glyphs[0x006] = _tile_subgrid(key_w, 8, 0)

    # Low/Boss-door Slot 2 outer frames ($0B0..$0B3)
    glyphs[0x0B0] = [r[:] for r in ns_top_jamb]
    glyphs[0x0B1] = [r[:] for r in ns_lintel]
    glyphs[0x0B2] = [r[:] for r in we_top_08a]
    glyphs[0x0B3] = [r[:] for r in we_mid_08b]

    # Bombable Cracks ($08C-$08F N/S, $0BC-$0BF W/E) carved cleanly onto donor walls
    crack_n = [r[:] for r in w_n]
    for cx, cy in (
        (6, 3), (7, 4), (8, 4), (9, 3), (7, 5), (8, 5), (6, 6), (8, 6),
        (9, 7), (7, 7), (6, 8), (7, 8), (8, 9), (10, 8), (6, 10), (8, 10),
        (7, 11), (9, 11), (8, 12), (7, 13),
    ):
        crack_n[cy][cx] = 3
        if cx + 1 < 16 and crack_n[cy][cx + 1] != 3:
            crack_n[cy][cx + 1] = 2
    glyphs[0x08C] = _tile_subgrid(crack_n, 0, 0)
    glyphs[0x08D] = _tile_subgrid(crack_n, 8, 0)
    glyphs[0x08E] = _tile_subgrid(crack_n, 0, 8)
    glyphs[0x08F] = _tile_subgrid(crack_n, 8, 8)

    crack_w = [r[:] for r in w_w]
    for cy, cx in (
        (6, 3), (7, 4), (8, 4), (9, 3), (7, 5), (8, 5), (6, 6), (8, 6),
        (9, 7), (7, 7), (6, 8), (7, 8), (8, 9), (10, 8), (6, 10), (8, 10),
        (7, 11), (9, 11), (8, 12), (7, 13),
    ):
        crack_w[cy][cx] = 3
        if cy + 1 < 16 and crack_w[cy + 1][cx] != 3:
            crack_w[cy + 1][cx] = 2
    glyphs[0x0BC] = _tile_subgrid(crack_w, 0, 0)
    glyphs[0x0BD] = _tile_subgrid(crack_w, 0, 8)
    glyphs[0x0BE] = _tile_subgrid(crack_w, 8, 0)
    glyphs[0x0BF] = _tile_subgrid(crack_w, 8, 8)

    # FancyExit ($2656) & CaveExit ($26F6) & Wall Torch Sconce ($120 -> $14D/$15D/$16D) in Slot 5
    # Safely avoid house furniture/shelves AND wall_profiles chars {$145,$152,$153,$155,$162,$163,$164,$165}!
    if not is_house:
        pillar = [
            [3, 0, 0, 1, 1, 2, 2, 3],
            [3, 0, 1, 1, 2, 2, 3, 3],
            [3, 1, 1, 2, 2, 2, 3, 3],
            [3, 0, 1, 1, 2, 2, 3, 3],
            [3, 0, 1, 1, 2, 2, 3, 3],
            [3, 0, 1, 1, 2, 2, 3, 3],
            [3, 1, 2, 2, 2, 3, 3, 3],
            [3, 3, 3, 3, 3, 3, 3, 3],
        ]
        # Replace FancyExit pillar with donor E6 / E3 / EC column texture if present
        if donor._png_grid_tiles is None:
            for cand_m in (0xE6, 0xE3, 0xEC, 0xE8):
                if cand_m * 8 + 8 <= len(donor.maps):
                    pm16, _ = _donor_meta_16(donor, cand_m)
                    pillar = _tile_subgrid(pm16, 0, 0)
                    break
        cap = [
            [3, 3, 3, 3, 3, 3, 3, 3],
            [3, 0, 0, 0, 0, 1, 2, 3],
            [3, 0, 1, 1, 1, 2, 3, 3],
            [3, 1, 2, 2, 2, 3, 3, 3],
            [3, 3, 3, 3, 3, 3, 3, 3],
            [3, 0, 1, 1, 2, 2, 3, 3],
            [3, 0, 1, 1, 2, 2, 3, 3],
            [3, 1, 2, 2, 2, 3, 3, 3],
        ]
        plinth = [
            [3, 0, 1, 1, 2, 2, 3, 3],
            [3, 1, 1, 2, 2, 2, 3, 3],
            [3, 3, 3, 3, 3, 3, 3, 3],
            [3, 0, 0, 0, 1, 2, 2, 3],
            [3, 0, 1, 1, 1, 2, 3, 3],
            [3, 1, 2, 2, 2, 2, 3, 3],
            [3, 2, 2, 3, 3, 3, 3, 3],
            [3, 3, 3, 3, 3, 3, 3, 3],
        ]
        sconce = [
            [3, 0, 1, 2, 2, 1, 0, 3],
            [3, 1, 2, 3, 3, 2, 1, 3],
            [3, 1, 2, 2, 2, 2, 1, 3],
            [-1, 3, 1, 2, 2, 1, 3, -1],
            [-1, -1, 3, 1, 2, 3, -1, -1],
            [-1, -1, 3, 1, 2, 3, -1, -1],
            [-1, -1, -1, 3, 3, -1, -1, -1],
            [-1, -1, -1, -1, -1, -1, -1, -1],
        ]
        for ch in (0x17C, 0x17F):
            glyphs[ch] = [r[:] for r in cap]
        for ch in (0x16C, 0x16F, 0x15C, 0x15F):
            glyphs[ch] = [r[:] for r in pillar]
        for ch in (0x14C, 0x14F):
            glyphs[ch] = [r[:] for r in plinth]
        # $14D/$15D/$16D/$17D are shared between FancyExit pillar inner shafts and $120 wall torch bracket
        glyphs[0x14D] = [r[:] for r in sconce]
        glyphs[0x15D] = [r[:] for r in pillar]
        glyphs[0x16D] = [r[:] for r in pillar]
        glyphs[0x17D] = [r[:] for r in cap]
        # $14E/$15E/$16E/$17E = CaveExit ($26F6) stone archway jambs (also pillar edge in FancyExit)
        glyphs[0x17E] = [r[:] for r in cap]
        glyphs[0x16E] = [r[:] for r in pillar]
        glyphs[0x15E] = [r[:] for r in pillar]
        glyphs[0x14E] = [r[:] for r in plinth]

    return glyphs


def build_anim_sheet_glyphs(
    style: dict,
    donor: Donor,
    disasm_root: Path | None,
    anim_sheets: set[int],
) -> dict[int, dict[int, list[list[int]]]]:
    """Build 3-frame (48-tile, rows 0..2) GBC animated tiles for sheets $5C and $5D/$5E/$5F."""
    sname = style["name"]
    s1 = _anim_png_tiles(disasm_root, "seasons", 1)
    s2 = _anim_png_tiles(disasm_root, "seasons", 2)
    s3 = _anim_png_tiles(disasm_root, "seasons", 3)
    a1 = _anim_png_tiles(disasm_root, "ages", 1)
    a2 = _anim_png_tiles(disasm_root, "ages", 2)
    out: dict[int, dict[int, list[list[int]]]] = {}

    for sheet_id in sorted(anim_sheets):
        tiles: dict[int, list[list[int]]] = {}
        if sheet_id == SHARED_ANIM_SHEET:
            # $5C: 3 frames (0, 16, 32) x 16 chars ($1C0..$1CF)
            for f in range(3):
                base = f * 16
                # $1C0/$1C1 = H-mirrored standing brazier ($120: top=$1C0, bottom=$1C1)
                t_top, t_bot = _torch_pair_vertical(f, "brazier")
                tiles[base + 0] = t_top
                tiles[base + 1] = t_bot
                # $1C2/$1C3 = H-mirrored wall sconce torch ($03D: top=$1C2, bottom=$1C3)
                w_top, w_bot = _torch_pair_vertical((f + 1) % 3, "sconce")
                tiles[base + 2] = w_top
                tiles[base + 3] = w_bot
                # $1C4/$1C5 = warp pad / portal glow ($F92)
                if s3 is not None:
                    tiles[base + 4] = s3[0x6C + f]
                    tiles[base + 5] = s3[0x80 + (f % 3)]
                # $1C6..$1CB = animated waterfall crest/curtain ($055/$056/$07F/$080/$F83)
                if a1 is not None:
                    tiles[base + 6] = a1[0xB0 + f * 4]
                    tiles[base + 7] = a1[0xB1 + f * 4]
                    tiles[base + 8] = a1[0xC0 + f * 4]
                    tiles[base + 9] = a1[0xC1 + f * 4]
                    tiles[base + 10] = a1[0xC2 + f * 4]
                    tiles[base + 11] = a1[0xC3 + f * 4]
                # $1CC = floor spikes ($0DF) across 3 shimmer frames
                tip = 0 if f == 0 else (1 if f == 1 else 0)
                tiles[base + 12] = [
                    [-1, -1, -1, 3, 3, -1, -1, -1],
                    [-1, -1, 3, tip, 1, 3, -1, -1],
                    [-1, -1, 3, 0, 2, 3, -1, -1],
                    [-1, 3, 0, 1, 2, 2, 3, -1],
                    [-1, 3, 0, 1, 2, 3, 3, -1],
                    [3, 0, 1, 2, 2, 3, 2, 3],
                    [3, 2, 2, 3, 3, 3, 3, 3],
                    [-1, 3, 3, 3, 3, 3, 3, -1],
                ]
                # $1CD/$1CE = crystal / switch diamond sparkle ($F93/$F96/$0BD)
                if a2 is not None:
                    tiles[base + 13] = a2[0x0C + f]
                    tiles[base + 14] = a2[0x1C + f]
                # $1CF = twinkling star pad ($FCA)
                star = [
                    [2, 2, 2, 0 if f == 1 else 1, 0 if f == 1 else 1, 2, 2, 2],
                    [2, 3, 2, 1, 1, 2, 3, 2],
                    [2, 2, 1, 0, 0, 1, 2, 2],
                    [0 if f == 0 else 1, 1, 0, 0, 0, 0, 1, 0 if f == 0 else 1],
                    [0 if f == 2 else 1, 1, 0, 0, 0, 0, 1, 0 if f == 2 else 1],
                    [2, 2, 1, 0, 0, 1, 2, 2],
                    [2, 3, 2, 1, 1, 2, 3, 2],
                    [2, 2, 2, 0 if f == 1 else 1, 0 if f == 1 else 1, 2, 2, 2],
                ]
                tiles[base + 15] = star
        elif sheet_id in (0x5D, 0x5E, 0x5F):
            # $5D/$5E/$5F: 3 frames (0, 16, 32) x 16 chars ($1B0..$1BF)
            use_lava = (sheet_id == 0x5E and sname in ("fire", "onox", "rites")) or (
                sheet_id in (0x5D, 0x5E) and sname == "volcanic"
            )
            zero_tile = [[0] * 8 for _ in range(8)]
            for f in range(3):
                base = f * 16
                # $1B0,$1B1 (shore edge) & $1BE,$1BF (foam ripple)
                if sname == "house" and sheet_id == 0x5E:
                    # Room $122 (b17, anim $5E) only uses $1B2 (hearth); zero unused $1B0..$1BF slots
                    for k in range(16):
                        tiles[base + k] = zero_tile
                else:
                    if a1 is not None:
                        tiles[base + 0] = a1[0x00 + f * 4]
                        tiles[base + 1] = a1[0x01 + f * 4]
                        tiles[base + 14] = a1[0x0C + f * 4]
                        tiles[base + 15] = a1[0x0D + f * 4]
                    tiles[base + 2] = zero_tile
                    tiles[base + 3] = zero_tile
                    tiles[base + 4] = zero_tile
                    tiles[base + 5] = zero_tile
                    # $1B6..$1B9 = Deep Water / Churning Lava ($0C9)
                    if use_lava and s2 is not None:
                        for q in range(4):
                            tiles[base + 6 + q] = s2[0x10 + f * 4 + q]
                    elif s1 is not None:
                        for q in range(4):
                            tiles[base + 6 + q] = s1[0x14 + f * 4 + q]
                    # $1BA..$1BD = Shallow Water / Magma Ripples ($0C8/$0D1)
                    if use_lava and s2 is not None:
                        for q in range(4):
                            tiles[base + 10 + q] = s2[0x00 + f * 4 + q]
                    elif a1 is not None:
                        for q in range(4):
                            tiles[base + 10 + q] = a1[0x00 + f * 4 + q]
                # $1B2 = hearth fire in house ($FD4, p6) or sparkling crystal gem in finale ($048, p7)
                if sname == "house":
                    hearth = [[3] * 8 for _ in range(8)]
                    _paint_rows(
                        hearth,
                        [
                            "..3333.." if f == 0 else "...33...",
                            ".365463." if f == 1 else "..3453..",
                            ".354453.",
                            ".365563.",
                            "36655663",
                            "36544563",
                            ".366663.",
                            "..3333..",
                        ],
                        0,
                        0,
                        {"3": 3, "4": 4, "5": 5, "6": 6},
                    )
                    tiles[base + 2] = hearth
                elif sname == "finale" and s3 is not None:
                    tiles[base + 2] = s3[0x7D + f]
                    tiles[base + 3] = s3[0x80 + f]
                    tiles[base + 5] = s3[0x8C + f]
        out[sheet_id] = tiles
    return out


def unflip(g, word):
    """Glyph to store so that drawing it with `word`'s flips shows g."""
    if word & 0x4000:
        g = [r[::-1] for r in g]
    if word & 0x8000:
        g = g[::-1]
    return g


def bank_5a_stream_budget(num_styles: int, num_streams: int) -> int:
    table_bytes = (
        gw.ROOM_COUNT
        + 256 * num_styles
        + 4 * num_streams
        + 2 * num_styles
        + 180 * num_styles
    )
    budget = BANK_CAPACITY - CODE_RESERVE - table_bytes
    if budget <= 0:
        raise ValueError(f"Bank $5A tables ({table_bytes} B) exceed bank capacity")
    return budget


def render_abyss_asm(
    styles: list[dict],
    sheet_map: list[dict[int, int]],
    streams: list[str],
    palettes: list[list[int]],
    stream_sizes: dict[str, int],
) -> tuple[str, dict[str, int]]:
    """Deterministically generate abyss_gbc.asm and bank usage metrics."""
    room_style = [0] * gw.ROOM_COUNT
    for sid, style in enumerate(styles, 1):
        for r in style["rooms"] + style["more_rooms"]:
            room_style[r] = sid

    lines = [
        "; Generated by Scripts/Generate/gen_abyss_gbc.py. Do not edit.",
        "; Styles: " + ", ".join(f"{i}={s['name']}" for i, s in enumerate(styles, 1)),
        "AbyssGbc_RoomStyle:",
    ]
    for i in range(0, gw.ROOM_COUNT, 16):
        lines.append("  db " + ", ".join(f"${v:02X}" for v in room_style[i:i + 16]))

    lines.append("AbyssGbc_SheetMap:")
    for smap in sheet_map:
        row = [smap.get(s, 0) for s in range(256)]
        for i in range(0, 256, 16):
            lines.append("  db " + ", ".join(f"${v:02X}" for v in row[i:i + 16]))

    lines.append("AbyssGbc_Ptr:")
    for stem in streams:
        lines.append(f"  dl AbyssGbc_{stem.replace('.', '_')} : db $00")

    lines.append("AbyssGbc_PalOffset:")
    lines.append("  dw " + ", ".join(f"${i * 180:04X}" for i in range(len(palettes))))

    lines.append("AbyssGbc_Pal:")
    for words in palettes:
        for i in range(0, len(words), 15):
            lines.append("  dw " + ", ".join(f"${w:04X}" for w in words[i:i + 15]))

    budget_a = bank_5a_stream_budget(len(styles), len(streams))
    if len(streams) > 255:
        raise ValueError(f"Abyss GBC sheet_map 1-byte stream ID overflow: {len(streams)} > 255")

    # Ordered stream segments: (key, capacity, closing assert, org for the next segment).
    segments = [
        # 128 B margin: first fit backfills $5A, and the table/code estimate in
        # bank_5a_stream_budget ran 35 B short (Jabu build crossed into $5B0023).
        ("5a", budget_a - BANK5A_FIRST_FIT_MARGIN, 'assert pc() <= $5B0000, "Abyss GBC bank $5A overrun"'),
        ("5b", BANK5B_CAPACITY, 'assert pc() <= $5BEE00, "Abyss GBC bank $5B overrun (GlaciaCave tail)"'),
        ("56", BANK56_CAPACITY, f'assert pc() <= ${BANK56_END:06X}, "Abyss GBC bank $56 upper-tail overrun"'),
        ("72", BANK72_CAPACITY, f'assert pc() <= ${BANK72_END:06X}, "Abyss GBC bank $72 overflow-segment overrun"'),
        ("7c", BANK7C_CAPACITY, f'assert pc() <= ${BANK7C_END:06X}, "Abyss GBC bank $7C Frog-tail segment overrun ($7CF020-$7CFFFF)"'),
        ("7d", BANK7D_CAPACITY, f'assert pc() <= ${BANK7D_END:06X}, "Abyss GBC bank $7D Fierce Deity-tail segment overrun ($7DF4C0-$7DFFFF)"'),
        ("5e", BANK5E_CAPACITY, f'assert pc() <= ${BANK5E_END:06X}, "Abyss GBC bank $5E TapRoll-tail segment overrun ($5EC400-$5ECBFF)"'),
        ("41", BANK41_CAPACITY, f'assert pc() <= ${BANK41_END:06X}, "Abyss GBC bank $41 WorldMap-tail segment overrun ($41D180-$41D7FF)"'),
    ]
    seg_orgs = {"5b": 0x5B8000, "56": BANK56_START, "72": BANK72_START, "7c": BANK7C_START, "7d": BANK7D_START, "5e": BANK5E_START, "41": BANK41_START}
    # First fit in stream order; if fragmentation leaves enough total bytes but no single
    # hole for a trailing stream, fall back to deterministic first-fit decreasing (FFD).
    # Labels are resolved symbolically by Asar so stream IDs / AbyssGbc_Ptr never change.
    def _pack(order: list[str]) -> tuple[dict[str, int], dict[str, list[str]]] | None:
        u = {key: 0 for key, _, _ in segments}
        p: dict[str, list[str]] = {key: [] for key, _, _ in segments}
        for stem in order:
            size = stream_sizes[stem]
            for key, cap, _ in segments:
                if u[key] + size <= cap:
                    u[key] += size
                    p[key].append(stem)
                    break
            else:
                return None
        return u, p

    packed = _pack(streams)
    if packed is None:
        packed = _pack(sorted(streams, key=lambda s: (-stream_sizes[s], s)))
    if packed is None:
        u = {key: 0 for key, _, _ in segments}
        for stem in sorted(streams, key=lambda s: (-stream_sizes[s], s)):
            size = stream_sizes[stem]
            for key, cap, _ in segments:
                if u[key] + size <= cap:
                    u[key] += size
                    break
            else:
                raise ValueError(f"Abyss GBC stream {stem} ({size} B) fits no segment; free: "
                                 + ", ".join(f"${k.upper()}={c - u[k]}" for k, c, _ in segments))
    used, placed = packed
    last = max(i for i, (key, _, _) in enumerate(segments) if placed[key] or i == 0)
    for i, (key, _, close) in enumerate(segments[:last + 1]):
        if i:
            lines.append(f"org ${seg_orgs[key]:06X}")
        for stem in placed[key]:
            lines.append(f'AbyssGbc_{stem.replace(".", "_")}: incbin "Dungeons/Data/abyss_gbc/{stem}.lz2"')
        lines.append(close)
    used_a, used_b, used_56, used_72 = used["5a"], used["5b"], used["56"], used["72"]

    metrics = {
        "bank5a_stream_budget": budget_a,
        "bank5a_stream_bytes": used_a,
        "bank5b_stream_bytes": used_b,
        "bank5b_free_bytes": BANK5B_CAPACITY - used_b,
        "bank56_stream_bytes": used_56,
        "bank56_free_bytes": BANK56_CAPACITY - used_56,
        "bank72_stream_bytes": used_72,
        "bank72_free_bytes": BANK72_CAPACITY - used_72,
        "bank7c_stream_bytes": used["7c"],
        "bank7c_free_bytes": BANK7C_CAPACITY - used["7c"],
        "bank7d_stream_bytes": used["7d"],
        "bank7d_free_bytes": BANK7D_CAPACITY - used["7d"],
        "bank5e_stream_bytes": used["5e"],
        "bank5e_free_bytes": BANK5E_CAPACITY - used["5e"],
        "bank41_stream_bytes": used["41"],
        "bank41_free_bytes": BANK41_CAPACITY - used["41"],
        "total_lz2_bytes": sum(used.values()),
    }
    return "\n".join(lines) + "\n", metrics


def generate_artifacts(
    rom: bytes,
    styles_path: Path,
    donor_root: Path | None,
    disasm_root: Path | None,
    *,
    sodacoma_root: Path | None = None,
    diagonal: str | None = None,
    deep: str | None = None,
    stairs: str | None = None,
    only_styles: set[str] | None = None,
    only_sheets: set[int] | None = None,
    existing_out_dir: Path | None = None,
) -> tuple[dict[str, bytes | str], dict[str, int]]:
    """Build all Abyss GBC artifacts in memory. Returns ({filename: content}, metrics)."""
    _, defaults, styles, styles_sha = load_styles_config(styles_path)
    diag_mode = diagonal or defaults["diagonal"]
    deep_mode = deep or defaults["deep"]
    stairs_mode = stairs or defaults["stairs"]
    skip_unchanged = defaults["skip_unchanged_sheets"]
    if only_sheets is not None and (not only_styles or existing_out_dir is None):
        raise ValueError("--only-sheets requires --only-styles and an existing_out_dir with coverage.json")

    existing_cov_styles: dict[str, dict] = {}
    if only_styles and existing_out_dir is not None:
        cov_p = existing_out_dir / "coverage.json"
        if cov_p.is_file():
            existing_cov_styles = json.loads(cov_p.read_text(encoding="utf-8")).get("styles", {})

    streams: list[str] = []
    sheet_map: list[dict[int, int]] = []
    palettes: list[list[int]] = []
    stream_sizes: dict[str, int] = {}
    seen_lz2: dict[bytes, tuple[str, int]] = {}
    artifacts: dict[str, bytes | str] = {}
    coverage_styles: dict[str, dict] = {}
    built_style_sheets: dict[str, dict[int, tuple[bytes, list[str], int]]] = {}

    for style in styles:
        voters = set(style["rooms"])
        rooms = style["rooms"] + style["more_rooms"]

        if only_styles and style["name"] not in only_styles and style["name"] in existing_cov_styles and existing_out_dir is not None:
            prev = existing_cov_styles[style["name"]]
            words = [int(w, 16) for w in prev["palette_words"]]
            palettes.append(words)
            smap_p: dict[int, int] = {}
            style_built_p: dict[int, tuple[bytes, list[str], int]] = {}
            prev_sheets = prev.get("sheets", {})
            for shex, sinfo in prev_sheets.items():
                if not isinstance(sinfo, dict) or not sinfo.get("remapped", True):
                    continue
                s_id = int(shex, 16)
                stem = sinfo.get("stream", f"{style['name']}.{shex}")
                lz2_data = (existing_out_dir / f"{stem}.lz2").read_bytes()
                if lz2_data in seen_lz2:
                    canon_stem, sid_num = seen_lz2[lz2_data]
                else:
                    canon_stem = stem
                    artifacts[f"{canon_stem}.txt"] = (existing_out_dir / f"{stem}.txt").read_text(encoding="utf-8")
                    artifacts[f"{canon_stem}.lz2"] = lz2_data
                    streams.append(canon_stem)
                    stream_sizes[canon_stem] = len(lz2_data)
                    sid_num = len(streams)
                    seen_lz2[lz2_data] = (canon_stem, sid_num)
                smap_p[s_id] = sid_num
                style_built_p[s_id] = (lz2_data, list(sinfo.get("donor_chars", [])), int(sinfo.get("posterized_chars", 0)))
            built_style_sheets[style["name"]] = style_built_p
            sheet_map.append(smap_p)
            preserved = dict(prev)
            preserved["rooms"] = [f"{r:02X}" for r in rooms]
            coverage_styles[style["name"]] = preserved
            continue

        slot_sheets: dict[int, set[int]] = defaultdict(set)
        slot_rooms: dict[tuple[int, int], list[int]] = defaultdict(list)
        pal_ids = []
        sheet_rooms = style["rooms"] if style.get("more_rooms_palette_only") else rooms
        for r in sheet_rooms:
            bs, pid = gw.room_blockset_palette(rom, r)
            pal_ids.append(pid)
            for slot, s in enumerate(gw.effective_slots(rom, bs)[:7]):
                slot_sheets[slot].add(s)
                slot_rooms[(slot, s)].append(r)
            anim_sheet = rom[gw.snes_pc(DUNG_ANIM_TABLE_SNES) + bs]
            if anim_sheet:
                slot_sheets[7].add(anim_sheet)
                slot_rooms[(7, anim_sheet)].append(r)
            slot_sheets[7].add(SHARED_ANIM_SHEET)
            slot_rooms[(7, SHARED_ANIM_SHEET)].append(r)

        if "custom" in style["donor"]:
            cspec = custom_styles.build_custom_style(style["donor"]["custom"])
            dedupe_base = style["donor"].get("dedupe_base")
            words = list(cspec["pal_words"])
            palettes.append(words)
            smap_c: dict[int, int] = {}
            cov_c: dict[str, dict | str] = {}
            style_built_c: dict[int, tuple[bytes, list[str], int]] = {}
            custom_sheets = cspec["sheets"]
            sheet_slots = dict(cspec.get("sheet_slots", {}))
            dedupe_sheets = set(cspec.get("dedupe_sheets", ()))
            dedupe_aliases = dict(cspec.get("dedupe_aliases", {}))
            sheet_aliases = dict(cspec.get("sheet_aliases", {}))
            base_map = built_style_sheets.get(dedupe_base, {}) if dedupe_base else {}

            # Ensure explicitly declared custom sheets (e.g. Slot 7 $0F) and aliases are included in slot_sheets.
            for cs_id, cs_slot in sheet_slots.items():
                slot_sheets[cs_slot].add(cs_id)
            for al_id, (al_slot, _) in dedupe_aliases.items():
                slot_sheets[al_slot].add(al_id)
            for al_id, (al_slot, _) in sheet_aliases.items():
                slot_sheets[al_slot].add(al_id)

            # Build primary custom sheets first so sheet_aliases can always reference them.
            for slot in sorted(slot_sheets):
                for s in sorted(slot_sheets[slot]):
                    if s not in custom_sheets or s in smap_c:
                        continue
                    g = custom_sheets[s]
                    non_empty = custom_styles.assert_sheet_gbc_4color(g, f"{style['name']}.{s:02X}")
                    lz2_data = lz2.compress(sc.grid_to_sheet(g))
                    if lz2_data in seen_lz2:
                        canon_stem, sid_num = seen_lz2[lz2_data]
                    else:
                        canon_stem = f"{style['name']}.{s:02X}"
                        artifacts[f"{canon_stem}.txt"] = sc.grid_to_text(g)
                        artifacts[f"{canon_stem}.lz2"] = lz2_data
                        streams.append(canon_stem)
                        stream_sizes[canon_stem] = len(lz2_data)
                        sid_num = len(streams)
                        seen_lz2[lz2_data] = (canon_stem, sid_num)
                    smap_c[s] = sid_num
                    dchars_hex = [f"{slot * 64 + t:03X}" for t in non_empty]
                    style_built_c[s] = (lz2_data, dchars_hex, 0)
                    cov_c[f"{s:02X}"] = {
                        "slot": slot,
                        "remapped": True,
                        "donor_chars": dchars_hex,
                        "posterized_chars": 0,
                        "stream": canon_stem,
                    }

            for slot in sorted(slot_sheets):
                for s in sorted(slot_sheets[slot]):
                    if s in smap_c or f"{s:02X}" in cov_c:
                        continue
                    if s in sheet_aliases:
                        _, target_s = sheet_aliases[s]
                        t_lz2, t_dchars, t_fb = style_built_c[target_s]
                        canon_stem, sid_num = seen_lz2[t_lz2]
                        smap_c[s] = sid_num
                        style_built_c[s] = (t_lz2, t_dchars, t_fb)
                        cov_c[f"{s:02X}"] = {
                            "slot": slot,
                            "remapped": True,
                            "donor_chars": list(t_dchars),
                            "posterized_chars": t_fb,
                            "stream": canon_stem,
                        }
                    elif s in dedupe_aliases and dedupe_aliases[s][1] in base_map:
                        _, base_s = dedupe_aliases[s]
                        base_lz2, base_dchars, base_fb = base_map[base_s]
                        canon_stem, sid_num = seen_lz2[base_lz2]
                        smap_c[s] = sid_num
                        style_built_c[s] = (base_lz2, base_dchars, base_fb)
                        cov_c[f"{s:02X}"] = {
                            "slot": slot,
                            "remapped": True,
                            "donor_chars": list(base_dchars),
                            "posterized_chars": base_fb,
                            "stream": canon_stem,
                        }
                    elif s in dedupe_sheets and s in base_map:
                        base_lz2, base_dchars, base_fb = base_map[s]
                        canon_stem, sid_num = seen_lz2[base_lz2]
                        smap_c[s] = sid_num
                        style_built_c[s] = (base_lz2, base_dchars, base_fb)
                        cov_c[f"{s:02X}"] = {
                            "slot": slot,
                            "remapped": True,
                            "donor_chars": list(base_dchars),
                            "posterized_chars": base_fb,
                            "stream": canon_stem,
                        }
                    else:
                        cov_c[f"{s:02X}"] = {
                            "slot": slot,
                            "remapped": False,
                            "donor_chars": [],
                            "posterized_chars": 0,
                        }
            built_style_sheets[style["name"]] = style_built_c
            sheet_map.append(smap_c)
            row_pal_c = cspec.get("row_pal", {r: r for r in range(2, 8)})
            coverage_styles[style["name"]] = {
                "rooms": [f"{r:02X}" for r in rooms],
                "row_palettes": {str(k): v for k, v in row_pal_c.items()},
                "row_votes": {str(r): {} for r in range(2, 8)},
                "extra_row_votes": {str(r): {} for r in range(2, 8)},
                "palette_words": [f"{w:04X}" for w in words],
                "sheets": cov_c,
            }
            continue

        donor = Donor(donor_root, disasm_root, style, sodacoma_root=sodacoma_root)

        glyph: dict[int, list] = {}
        votes: dict[int, Counter] = defaultdict(Counter)
        extra_votes: dict[int, Counter] = defaultdict(Counter)

        def place(word, meta, col, row, tally=votes, shades=None):
            c = word & 0x3FF
            g, p = donor.quadrant(meta, col % 2, row % 2)
            if shades:
                g = [[shades[v] for v in ln] for ln in g]
            if tally is not None:
                tally[(word >> 10) & 7][p] += 1
            if c not in glyph:
                glyph[c] = unflip(g, word)

        floor_meta = style["floor_meta"]
        for obj, (meta, shades) in style["accent_floors"].items():
            for (col, row), w in zip(FLOOR_SHAPE, object_words(rom, obj, 8)):
                place(w, meta, col, row, None, shades)
        for inlay in style["inlays"]:
            meta, shades = style["accent_floors"][inlay["under"]]
            under_c = object_words(rom, inlay["under"], 1)[0] & 0x3FF
            ws = object_words(rom, inlay["object"], 16 * inlay["blocks"])
            for k, w in enumerate(ws):
                c = w & 0x3FF
                if c == under_c or c in glyph:
                    continue
                col, row = COLMAJ_4x4[k % 16]
                slot = c // 64
                sheet = gw.effective_slots(rom, gw.room_blockset_palette(rom, rooms[0])[0])[slot]
                data, _ = st.decomp(rom, dungeon_sheet_ptr(rom, sheet))
                sg = sc.sheet_to_grid(bytes(data[:0x600]))
                tx, ty = (c % 16) * 8, ((c % 64) // 16) * 8
                src = [[sg[ty + y][tx + x] for x in range(8)] for y in range(8)]
                src = unflip(src, w)
                ug, _ = donor.quadrant(meta, (col + 1) % 2, row % 2)
                out = [
                    [inlay["keep"][src[y][x]] if src[y][x] in inlay["keep"] else shades[ug[y][x]]
                     for x in range(8)]
                    for y in range(8)
                ]
                glyph[c] = unflip(out, w)

        extra = {**EXTRA_ROLE_OBJECTS, **DEEP_STYLES[deep_mode], **STAIR_STYLES[stairs_mode]}
        for roles, tally in ((ROLE_OBJECTS, votes), (extra, extra_votes)):
            for obj, (meta, shape) in roles.items():
                for (col, row), w in zip(shape, object_words(rom, obj, len(shape))):
                    place(w, meta, col, row, tally)
        for obj, meta in FILL_OBJECTS.items():
            place(object_words(rom, obj, 1)[0], meta, 0, 0, None)
        if diag_mode == "slope45":
            slope_tiles = synthesize_slope45_diagonals(donor)
            diag_words = object_words(rom, DIAGONAL_OBJECTS[0], 5)
            for w, dg in zip(diag_words[:4], slope_tiles):
                c = w & 0x3FF
                if c not in glyph:
                    glyph[c] = unflip(dg, w)
            if style["diag_face_row"] is not None:
                face_words = object_words(rom, BOTTOM_DIAGONAL, 5)
                if [w & 0x3FF for w in face_words] != [0x049, 0x04A, 0x04B, 0x09C, 0x0AB]:
                    raise ValueError(f"unexpected $015 words {[f'{w:04X}' for w in face_words]}")
                for w, dg in zip(face_words, synthesize_slope45_face(donor, style, slope_tiles)):
                    glyph[w & 0x3FF] = unflip(dg, w)
            # Keep 5th vanilla diagonal floor-edge tile ($0AB) remapped cleanly if ever referenced
            place(diag_words[4], 0xB0, 0, 1, None)
        else:
            diag = {
                w & 0x3FF: spec
                for w, spec in zip(object_words(rom, DIAGONAL_OBJECTS[0], 5), DIAGONAL_STYLES[diag_mode])
            }
            for obj in DIAGONAL_OBJECTS:
                for w in object_words(rom, obj, 5):
                    if (w & 0x3FF) in diag:
                        meta, col, row = diag[w & 0x3FF]
                        place(w, meta, col, row, None)

        table = gw.room_object_table(rom, rooms)
        skip_floors = set(style["skip_floors"])
        for r in rooms:
            p = gw.snes_pc(table + 3 * r)
            b = rom[gw.snes_pc(int.from_bytes(rom[p:p + 3], "little"))]
            for f in (b >> 4, b & 0xF):
                if f in skip_floors:
                    continue
                for k in range(8):
                    w = gw.rom_word(rom, gw.OBJ_TABLE_PC + f * 16 + 2 * k)
                    col, row = FLOOR_SHAPE[k]
                    place(w, floor_meta, col, row, votes if r in voters else None)

        floor_pal = donor.quadrant(floor_meta, 0, 0)[1]
        row_pal = {}
        for r in range(2, 8):
            tally = votes[r] or extra_votes[r]
            row_pal[r] = tally.most_common(1)[0][0] if tally else floor_pal
        row_pal.update(style["row_pal"])

        like = style["posterize_like"]
        snes = gw.palette(rom, gw.room_blockset_palette(rom, like)[1] if like is not None else pal_ids[0])
        mean = {}
        for i in range(1, 8):
            vals = []
            for r in range(6):
                w = snes[r * 15 + (i - 1)]
                vals.append(lum(((w & 31) * 8, ((w >> 5) & 31) * 8, ((w >> 10) & 31) * 8)))
            mean[i] = sum(vals) / len(vals)
        fp = donor.pal[floor_pal]
        donor_rank = sorted(range(4), key=lambda k: -lum(c5(fp[k])))
        ranked = sorted(mean, key=lambda i: -mean[i])
        quant = {0: 0}
        for n, i in enumerate(ranked):
            quant[i] = donor_rank[min(3, n * 4 // 7)] + 1

        inv = {}
        for i in range(1, 8):
            inv.setdefault(quant[i] - 1, i)
        accent = style["accent"]
        spare = sorted(
            (i for i in range(1, 8) if i not in inv.values()),
            key=lambda i: donor_rank.index(quant[i] - 1),
        )
        pix = {**inv, **{4 + k: i for k, i in enumerate(spare)}}
        words = []
        triforce_gold = style.get("triforce_gold_rgb")
        accent_half = style.get("accent_half", "both")
        explicit_rows = style.get("palette_rows")
        if explicit_rows:
            def _bgr555_rgb8(rgb8: tuple[int, int, int]) -> int:
                r8, g8, b8 = rgb8
                return ((b8 >> 3) << 10) | ((g8 >> 3) << 5) | (r8 >> 3)
            for r in range(2, 8):
                rs = explicit_rows[r]
                lpd, lpm, lpl = (_bgr555_rgb8(c) for c in rs["lo_pri"])
                lad, lam, lal = (_bgr555_rgb8(c) for c in rs["lo_acc"])
                hpd, hpm, hpl = (_bgr555_rgb8(c) for c in rs["hi_pri"])
                had, ham, hal = (_bgr555_rgb8(c) for c in rs["hi_acc"])
                words.extend([
                    0x0000, lpd, lpl, lal, lad, lpm, lam, lpl,
                    0x0000, hpd, hpl, hal, had, hpm, ham,
                ])
        else:
            for r in range(2, 8):
                cols = donor.pal[row_pal[r]]
                base_half = [cols[quant[i] - 1] for i in range(1, 8)]
                lo_half = list(base_half)
                hi_half = list(base_half)
                if r in accent:
                    acc = sorted(donor.pal[accent[r]][:3], key=lambda c: -lum(c5(c)))
                    targets = []
                    if accent_half in ("both", "low"):
                        targets.append(lo_half)
                    if accent_half in ("both", "high"):
                        targets.append(hi_half)
                    for target in targets:
                        for k, i in enumerate(spare):
                            target[i - 1] = acc[k]
                        if triforce_gold is not None:
                            target[inv[0] - 1] = _rgb8_to_5(triforce_gold)
                row = lo_half + [cols[0]] + hi_half
                for c in row:
                    words.append(c[0] | (c[1] << 5) | (c[2] << 10))
        palettes.append(words)

        for door_c, door_g in build_door_glyphs(style, donor, disasm_root).items():
            glyph.setdefault(door_c, door_g)

        anim_glyphs = build_anim_sheet_glyphs(style, donor, disasm_root, slot_sheets.get(7, set()))
        acc_rows = set(accent.keys())
        if triforce_gold is not None:
            acc_rows.add(2)
        global_acc = bool(acc_rows and 2 in acc_rows)
        spare_set = set(spare)
        sheet_acc_cache: dict[tuple[int, ...], set[int]] = {}

        smap: dict[int, int] = {}
        cov: dict[str, dict | str] = {}
        style_built: dict[int, tuple[bytes, list[str], int]] = {}
        prev_style_sheets = (
            existing_cov_styles.get(style["name"], {}).get("sheets", {})
            if (only_sheets is not None and existing_out_dir is not None)
            else {}
        )
        for slot in sorted(slot_sheets):
            for s in sorted(slot_sheets[slot]):
                if s in smap or f"{s:02X}" in cov:
                    continue
                if only_sheets is not None and s not in only_sheets and f"{s:02X}" in prev_style_sheets and existing_out_dir is not None:
                    prev_sinfo = prev_style_sheets[f"{s:02X}"]
                    if isinstance(prev_sinfo, dict) and prev_sinfo.get("remapped", True):
                        prev_stem = prev_sinfo.get("stream", f"{style['name']}.{s:02X}")
                        lz2_data = (existing_out_dir / f"{prev_stem}.lz2").read_bytes()
                        if lz2_data in seen_lz2:
                            canon_stem, sid_num = seen_lz2[lz2_data]
                        else:
                            canon_stem = prev_stem
                            artifacts[f"{canon_stem}.txt"] = (existing_out_dir / f"{prev_stem}.txt").read_text(encoding="utf-8")
                            artifacts[f"{canon_stem}.lz2"] = lz2_data
                            streams.append(canon_stem)
                            stream_sizes[canon_stem] = len(lz2_data)
                            sid_num = len(streams)
                            seen_lz2[lz2_data] = (canon_stem, sid_num)
                        smap[s] = sid_num
                        style_built[s] = (
                            lz2_data,
                            list(prev_sinfo.get("donor_chars", [])),
                            int(prev_sinfo.get("posterized_chars", 0)),
                        )
                        preserved_entry = dict(prev_sinfo)
                        preserved_entry["stream"] = canon_stem
                        cov[f"{s:02X}"] = preserved_entry
                    else:
                        cov[f"{s:02X}"] = dict(prev_sinfo) if isinstance(prev_sinfo, dict) else prev_sinfo
                    continue
                addr = dungeon_sheet_ptr(rom, s)
                data, _ = st.decomp(rom, addr)
                if len(data) < 0x600:
                    cov[f"{s:02X}"] = "skipped: not a 0x600-byte 3bpp sheet"
                    continue
                orig = sc.sheet_to_grid(bytes(data[:0x600]))
                g = [row[:] for row in orig]
                donor_chars, fallback = [], []
                anim_map = anim_glyphs.get(s) if slot == 7 else None
                acc_chars = None
                if acc_rows and not global_acc and slot in (5, 6):
                    rk = tuple(slot_rooms[(slot, s)])
                    if rk not in sheet_acc_cache:
                        sheet_acc_cache[rk] = _collect_accent_chars(rom, list(rk), acc_rows)
                    acc_chars = sheet_acc_cache[rk]
                for t in range(64):
                    tx, ty = (t % 16) * 8, (t // 16) * 8
                    c = slot * 64 + t
                    if anim_map is not None:
                        if t >= 48:
                            # Row 3 ($48..$63) is unused by $00D337; zero out to maximize LZ2 savings
                            for y in range(8):
                                for x in range(8):
                                    g[ty + y][tx + x] = 0
                            continue
                        dg = anim_map.get(t)
                    else:
                        dg = glyph.get(c)
                    if dg is None and c in GLOBALLY_UNUSED_SLOT0_4:
                        for y in range(8):
                            for x in range(8):
                                g[ty + y][tx + x] = 0
                        continue
                    # For Slots 5..6 under row-3/6 accents, rewrite only tiles actually rendered on an accented row
                    # in rooms that load this sheet and touch `spare`; Slots 0..4 stay uniform for LZ2 deduplication.
                    tile_has_spare = True
                    if slot in (5, 6) and acc_chars is not None:
                        tile_has_spare = (c in acc_chars) and any(
                            g[ty + yy][tx + xx] in spare_set for yy in range(8) for xx in range(8)
                        )
                    need_acc = bool(accent) and (anim_map is not None or acc_chars is None or tile_has_spare)
                    tile_rewrote = False
                    for y in range(8):
                        for x in range(8):
                            v = g[ty + y][tx + x]
                            if dg:
                                gv = dg[y][x]
                                g[ty + y][tx + x] = 0 if gv < 0 else pix[gv]
                            elif need_acc and v:
                                g[ty + y][tx + x] = inv[quant[v] - 1]
                                tile_rewrote = True
                    if dg:
                        donor_chars.append(c if anim_map is None else ((0x1C0 if s == SHARED_ANIM_SHEET else 0x1B0) + (t % 16)))
                    elif tile_rewrote and any(g[ty + y][tx + x] for y in range(8) for x in range(8)):
                        fallback.append(c)

                # Optional per-style tile Accent remap (Primary {2,6,3} -> Accent {5,7,4})
                remap_tids = style.get("accent_remap_tiles", {}).get(s)
                if remap_tids:
                    _pri_to_acc = {0: 0, 1: 1, 2: 5, 6: 7, 3: 4, 4: 4, 5: 5, 7: 7}
                    for rt in remap_tids:
                        rtx, rty = (rt % 16) * 8, (rt // 16) * 8
                        for yy in range(8):
                            for xx in range(8):
                                g[rty + yy][rtx + xx] = _pri_to_acc[g[rty + yy][rtx + xx]]

                # Optional crisp 8x16 faceted GBC Rupee in R6_LO Accent at $5C tiles $04/$05 (all 3 frames).
                # Outer pixels use floor base idx 2 (NOT idx 0) so BG1 single-layer rooms never show black boxes.
                if s == SHARED_ANIM_SHEET and style.get("rupee_5c_accent"):
                    for fr in range(3):
                        rupee_rows = [
                            [2, 2, 2, 1, 1, 2, 2, 2],
                            [2, 2, 1, 4, 7, 1, 2, 2],
                            [2, 1, 4, 4, 7, 5, 1, 2],
                            [1, 4, 4, 7, 7, 5, 5, 1],
                            [1, 4, 7, 7, 7, 7, 5, 1],
                            [1, 4, 7, 7, 7, 7, 5, 1],
                            [1, 7, 7, 7, 7, 5, 5, 1],
                            [1, 7, 7, 7, 7, 5, 5, 1],
                            [1, 7, 7, 7, 7, 5, 5, 1],
                            [1, 7, 7, 7, 5, 5, 5, 1],
                            [1, 7, 7, 5, 5, 5, 5, 1],
                            [1, 7, 5, 5, 5, 5, 5, 1],
                            [2, 1, 7, 5, 5, 5, 1, 2],
                            [2, 2, 1, 5, 5, 1, 2, 2],
                            [2, 2, 2, 1, 1, 2, 2, 2],
                            [2, 2, 2, 2, 2, 2, 2, 2],
                        ]
                        if fr == 0:
                            rupee_rows[4][3] = 4
                            rupee_rows[5][2] = 4
                        elif fr == 1:
                            rupee_rows[5][3] = 4
                            rupee_rows[6][3] = 4
                            rupee_rows[6][4] = 4
                        else:
                            rupee_rows[4][3] = 4
                            rupee_rows[7][3] = 4
                        for part_off, sub_rows in ((4, rupee_rows[:8]), (5, rupee_rows[8:])):
                            rt = fr * 16 + part_off
                            rtx, rty = (rt % 16) * 8, (rt // 16) * 8
                            for yy in range(8):
                                for xx in range(8):
                                    g[rty + yy][rtx + xx] = sub_rows[yy][xx]

                identical = (g == orig)
                remapped = not (skip_unchanged and identical)
                canon_stem = None
                if remapped:
                    lz2_data = lz2.compress(sc.grid_to_sheet(g))
                    if lz2_data in seen_lz2:
                        canon_stem, sid_num = seen_lz2[lz2_data]
                    else:
                        canon_stem = f"{style['name']}.{s:02X}"
                        txt_data = sc.grid_to_text(g)
                        artifacts[f"{canon_stem}.txt"] = txt_data
                        artifacts[f"{canon_stem}.lz2"] = lz2_data
                        streams.append(canon_stem)
                        stream_sizes[canon_stem] = len(lz2_data)
                        sid_num = len(streams)
                        seen_lz2[lz2_data] = (canon_stem, sid_num)
                    smap[s] = sid_num
                    style_built[s] = (lz2_data, [f"{c:03X}" for c in donor_chars], len(fallback))
                entry_cov = {
                    "slot": slot,
                    "remapped": remapped,
                    "donor_chars": [f"{c:03X}" for c in donor_chars],
                    "posterized_chars": len(fallback),
                }
                if canon_stem is not None:
                    entry_cov["stream"] = canon_stem
                cov[f"{s:02X}"] = entry_cov
        built_style_sheets[style["name"]] = style_built
        sheet_map.append(smap)
        coverage_styles[style["name"]] = {
            "rooms": [f"{r:02X}" for r in rooms],
            "row_palettes": {str(k): v for k, v in row_pal.items()},
            "row_votes": {str(r): dict(sorted(votes[r].items())) for r in range(2, 8)},
            "extra_row_votes": {str(r): dict(sorted(extra_votes[r].items())) for r in range(2, 8)},
            "palette_words": [f"{w:04X}" for w in words],
            "sheets": cov,
        }

    asm_text, metrics = render_abyss_asm(styles, sheet_map, streams, palettes, stream_sizes)
    artifacts["abyss_gbc.asm"] = asm_text
    coverage_doc = {
        "schema_version": 2,
        "styles_sha256": styles_sha,
        "streams": streams,
        "bank_metrics": metrics,
        "styles": coverage_styles,
    }
    artifacts["coverage.json"] = json.dumps(coverage_doc, indent=1) + "\n"
    metrics["styles"] = len(styles)
    metrics["rooms"] = sum(len(s["rooms"]) + len(s["more_rooms"]) for s in styles)
    metrics["streams"] = len(streams)
    return artifacts, metrics


def cmd_build(a: argparse.Namespace) -> int:
    out_dir = Path(a.out_dir)
    styles_path = Path(a.styles) if a.styles else (out_dir / "styles.json")
    rom = Path(a.rom).read_bytes()
    if not st.relocated(rom):
        print(
            "[WARN] --rom appears unpatched (sheet table not relocated); pass a built oos168x.sfc "
            "so Bank $01 wall_profile_selector object words match runtime.",
            file=sys.stderr,
        )
    donor_root = Path(a.donor) if a.donor else None
    disasm_root = Path(a.oracles_disasm) if a.oracles_disasm else (DEFAULT_DISASM if DEFAULT_DISASM.is_dir() else None)
    sodacoma_root = Path(a.sodacoma) if a.sodacoma else (DEFAULT_SODACOMA if DEFAULT_SODACOMA.is_dir() else None)

    only_styles = (
        {tok.strip() for tok in a.only_styles.split(",") if tok.strip()}
        if getattr(a, "only_styles", None)
        else None
    )
    only_sheets = (
        {int(tok.strip(), 16) for tok in a.only_sheets.split(",") if tok.strip()}
        if getattr(a, "only_sheets", None)
        else None
    )
    artifacts, metrics = generate_artifacts(
        rom, styles_path, donor_root, disasm_root,
        sodacoma_root=sodacoma_root,
        diagonal=a.diagonal, deep=a.deep, stairs=a.stairs,
        only_styles=only_styles,
        only_sheets=only_sheets,
        existing_out_dir=out_dir if only_styles else None,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    expected_names = set(artifacts.keys())
    # Remove stale .txt/.lz2 files from earlier style configurations
    for stale in sorted(out_dir.iterdir()):
        if stale.suffix in (".txt", ".lz2") and stale.name not in expected_names:
            stale.unlink()
    for name, content in sorted(artifacts.items()):
        target = out_dir / name
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")

    print(
        f"styles={metrics['styles']} rooms={metrics['rooms']} streams={metrics['streams']} "
        f"lz2_bytes={metrics['total_lz2_bytes']} "
        f"bank5A_streams={metrics['bank5a_stream_bytes']}/{metrics['bank5a_stream_budget']} "
        f"bank5B_streams={metrics['bank5b_stream_bytes']}/{BANK5B_CAPACITY} "
        f"bank56_streams={metrics['bank56_stream_bytes']}/{BANK56_CAPACITY} "
        f"bank72_streams={metrics['bank72_stream_bytes']}/{BANK72_CAPACITY} "
        f"bank7C_streams={metrics.get('bank7c_stream_bytes', 0)}/{BANK7C_CAPACITY} "
        f"bank7D_streams={metrics.get('bank7d_stream_bytes', 0)}/{BANK7D_CAPACITY} "
        f"bank5E_streams={metrics.get('bank5e_stream_bytes', 0)}/{BANK5E_CAPACITY} "
        f"bank41_streams={metrics.get('bank41_stream_bytes', 0)}/{BANK41_CAPACITY}"
    )
    return 0


def cmd_check(a: argparse.Namespace) -> int:
    out_dir = Path(a.out_dir)
    styles_path = Path(a.styles) if a.styles else (out_dir / "styles.json")
    errors: list[str] = []

    try:
        _, _, styles, styles_sha = load_styles_config(styles_path)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[FAIL] styles.json validation failed: {exc}", file=sys.stderr)
        return 1

    cov_path = out_dir / "coverage.json"
    asm_path = out_dir / "abyss_gbc.asm"
    if not cov_path.is_file():
        errors.append(f"Missing {cov_path}")
    if not asm_path.is_file():
        errors.append(f"Missing {asm_path}")
    if errors:
        for e in errors:
            print(f"[FAIL] {e}", file=sys.stderr)
        return 1

    cov_doc = json.loads(cov_path.read_text(encoding="utf-8"))
    if cov_doc.get("styles_sha256") != styles_sha:
        errors.append(
            f"styles.json digest drift: coverage.json has {cov_doc.get('styles_sha256')!r}, "
            f"styles.json has {styles_sha!r} (re-run build)"
        )

    cov_styles = cov_doc.get("styles", {})
    expected_style_names = [s["name"] for s in styles]
    if list(cov_styles.keys()) != expected_style_names:
        errors.append(
            f"Style order/set mismatch: styles.json={expected_style_names} vs coverage.json={list(cov_styles.keys())}"
        )

    streams = cov_doc.get("streams", [])
    stream_index = {stem: idx for idx, stem in enumerate(streams, 1)}
    sheet_map: list[dict[int, int]] = []
    palettes: list[list[int]] = []
    stream_sizes: dict[str, int] = {}
    expected_stems: set[str] = set()

    for style in styles:
        name = style["name"]
        centry = cov_styles.get(name)
        if not isinstance(centry, dict):
            errors.append(f"Missing coverage entry for style {name!r}")
            continue
        expected_rooms = [f"{r:02X}" for r in style["rooms"] + style["more_rooms"]]
        if centry.get("rooms") != expected_rooms:
            errors.append(f"Style {name!r} rooms mismatch: styles.json={expected_rooms} vs coverage.json={centry.get('rooms')}")
        for rk, rv in style["row_pal"].items():
            if centry.get("row_palettes", {}).get(str(rk)) != rv:
                errors.append(
                    f"Style {name!r} row_pal[{rk}] mismatch: styles.json={rv} vs coverage.json={centry.get('row_palettes', {}).get(str(rk))}"
                )
        pwords_hex = centry.get("palette_words", [])
        if len(pwords_hex) != 90:
            errors.append(f"Style {name!r} palette_words has {len(pwords_hex)} words (expected 90)")
            palettes.append([0] * 90)
        else:
            palettes.append([int(w, 16) for w in pwords_hex])

        smap: dict[int, int] = {}
        for shex, sinfo in centry.get("sheets", {}).items():
            if not isinstance(sinfo, dict) or not sinfo.get("remapped", True):
                continue
            stem = sinfo.get("stream", f"{name}.{shex}")
            expected_stems.add(stem)
            if stem not in stream_index:
                errors.append(f"Remapped sheet {stem} missing from coverage.json streams list")
            else:
                smap[int(shex, 16)] = stream_index[stem]
        sheet_map.append(smap)

    if set(streams) != expected_stems or len(streams) != len(set(streams)):
        errors.append(
            f"Stream list mismatch: streams={len(streams)} expected_remapped={len(expected_stems)}"
        )

    # Verify every .txt -> .lz2 matches deterministically and no orphan files exist
    for stem in streams:
        txt_p = out_dir / f"{stem}.txt"
        lz2_p = out_dir / f"{stem}.lz2"
        if not txt_p.is_file():
            errors.append(f"Missing {txt_p.name}")
            continue
        if not lz2_p.is_file():
            errors.append(f"Missing {lz2_p.name}")
            continue
        expected_lz2 = lz2.compress(sc.grid_to_sheet(sc.text_to_grid(txt_p.read_text(encoding="utf-8"))))
        actual_lz2 = lz2_p.read_bytes()
        if expected_lz2 != actual_lz2:
            errors.append(
                f"Drift in {lz2_p.name}: checked-in ({len(actual_lz2)} B) != recompressed {txt_p.name} ({len(expected_lz2)} B)"
            )
        stream_sizes[stem] = len(actual_lz2)

    disk_sheet_files = {p.name for p in out_dir.iterdir() if p.suffix in (".txt", ".lz2")}
    expected_sheet_files = {f"{stem}.{ext}" for stem in expected_stems for ext in ("txt", "lz2")}
    orphans = sorted(disk_sheet_files - expected_sheet_files)
    if orphans:
        errors.append(f"Orphan sheet files in {out_dir}: {', '.join(orphans[:10])}")

    if not errors:
        try:
            expected_asm, metrics = render_abyss_asm(styles, sheet_map, streams, palettes, stream_sizes)
        except ValueError as exc:
            errors.append(str(exc))
            expected_asm, metrics = "", {}
        else:
            actual_asm = asm_path.read_text(encoding="utf-8")
            if expected_asm != actual_asm:
                diff = "".join(
                    difflib.unified_diff(
                        actual_asm.splitlines(keepends=True),
                        expected_asm.splitlines(keepends=True),
                        fromfile="abyss_gbc.asm (checked-in)",
                        tofile="abyss_gbc.asm (expected)",
                        n=2,
                    )
                )
                errors.append(f"abyss_gbc.asm drift detected:\n{diff[:1200]}")

    # Optional full ROM + donor deterministic rebuild verification
    if not errors and a.rom:
        rom_bytes = Path(a.rom).read_bytes()
        donor_root = Path(a.donor) if a.donor else None
        disasm_root = Path(a.oracles_disasm) if a.oracles_disasm else (DEFAULT_DISASM if DEFAULT_DISASM.is_dir() else None)
        sodacoma_root = Path(a.sodacoma) if a.sodacoma else (DEFAULT_SODACOMA if DEFAULT_SODACOMA.is_dir() else None)
        rebuilt, _ = generate_artifacts(
            rom_bytes, styles_path, donor_root, disasm_root,
            sodacoma_root=sodacoma_root,
            diagonal=a.diagonal, deep=a.deep, stairs=a.stairs,
        )
        for name, expected in sorted(rebuilt.items()):
            p = out_dir / name
            if not p.is_file():
                errors.append(f"Full rebuild check: missing {name}")
                continue
            actual = p.read_bytes() if isinstance(expected, bytes) else p.read_text(encoding="utf-8")
            if actual != expected:
                errors.append(f"Full rebuild check: drift in {name}")

    if errors:
        for e in errors:
            print(f"[FAIL] {e}", file=sys.stderr)
        return 1

    print(
        f"[OK] abyss_gbc check passed: styles={len(styles)} "
        f"rooms={sum(len(s['rooms']) + len(s['more_rooms']) for s in styles)} "
        f"streams={len(streams)} lz2_bytes={metrics['total_lz2_bytes']} "
        f"bank5A_streams={metrics['bank5a_stream_bytes']}/{metrics['bank5a_stream_budget']} "
        f"bank5B_streams={metrics['bank5b_stream_bytes']}/{BANK5B_CAPACITY} "
        f"bank56_streams={metrics['bank56_stream_bytes']}/{BANK56_CAPACITY} "
        f"bank72_streams={metrics['bank72_stream_bytes']}/{BANK72_CAPACITY} "
        f"bank7C_streams={metrics.get('bank7c_stream_bytes', 0)}/{BANK7C_CAPACITY} "
        f"bank7D_streams={metrics.get('bank7d_stream_bytes', 0)}/{BANK7D_CAPACITY} "
        f"bank5E_streams={metrics.get('bank5e_stream_bytes', 0)}/{BANK5E_CAPACITY} "
        f"bank41_streams={metrics.get('bank41_stream_bytes', 0)}/{BANK41_CAPACITY}"
    )
    return 0


def _load_font(size: int):
    from PIL import ImageFont
    for candidate in (
        "/System/Library/Fonts/Menlo.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ):
        if os.path.exists(candidate):
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def _bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    return (((w & 31) * 255) // 31, (((w >> 5) & 31) * 255) // 31, (((w >> 10) & 31) * 255) // 31)


def _render_sheet_strip_fallback(rom: bytes, slots: list[int], pal_words: list[int], overrides: dict[int, bytes]):
    """Pure-Python 3bpp sheet strip preview fallback when z3ed is unavailable."""
    from PIL import Image
    # 7 sheets side by side (each 128x32 -> scaled 1x or stacked 2x4 -> 384x160)
    tile_w, tile_h = 128, 32
    cols_n = 2
    rows_n = (len(slots) + 1) // 2
    img = Image.new("RGB", (cols_n * tile_w + 8, rows_n * (tile_h + 14) + 8), (18, 18, 22))
    px = img.load()
    # Use row 2 palette (first 15 colors, index 0 = black)
    pal_rgb = [(0, 0, 0)] + [_bgr555_to_rgb(pal_words[i]) for i in range(7)]
    for idx, s in enumerate(slots):
        if s in overrides:
            raw, _ = lz2.decompress(overrides[s], 0)
        else:
            raw, _ = st.decomp(rom, dungeon_sheet_ptr(rom, s))
        grid = sc.sheet_to_grid(bytes(raw[:0x600])) if len(raw) >= 0x600 else [[0] * 128 for _ in range(32)]
        ox = (idx % cols_n) * tile_w + 4
        oy = (idx // cols_n) * (tile_h + 14) + 14
        for y in range(min(32, len(grid))):
            for x in range(min(128, len(grid[y]))):
                px[ox + x, oy + y] = pal_rgb[grid[y][x] & 7]
    return img.resize((384, 384), Image.NEAREST)


def _render_room_z3ed(z3ed: Path, rom_path: Path, room: int, out_png: Path, flags: list[str]) -> None:
    proc = subprocess.run(
        [str(z3ed), "dungeon-render", f"--rom={rom_path}", f"--room=0x{room:03X}", f"--output={out_png}", "--format=json", *flags],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"z3ed dungeon-render failed for 0x{room:03X}: {(proc.stderr or proc.stdout).strip()[:300]}")


def cmd_preview_room(a: argparse.Namespace) -> int:
    from PIL import Image, ImageDraw

    out_dir = Path(a.out_dir)
    styles_path = Path(a.styles) if a.styles else (out_dir / "styles.json")
    _, _, styles, _ = load_styles_config(styles_path)
    cov_doc = json.loads((out_dir / "coverage.json").read_text(encoding="utf-8"))
    cov_styles = cov_doc.get("styles", {})

    rom_path = Path(a.rom)
    if not rom_path.is_file():
        print(f"[FAIL] ROM not found: {rom_path}", file=sys.stderr)
        return 1
    rom = rom_path.read_bytes()

    room_ids: list[int] = []
    for raw_arg in a.preview_room:
        for tok in raw_arg.split(","):
            tok = tok.strip()
            if tok:
                rid = parse_room_id(tok)
                if not (0 <= rid < gw.ROOM_COUNT):
                    print(f"[FAIL] Room ID 0x{rid:03X} out of range", file=sys.stderr)
                    return 1
                room_ids.append(rid)
    if not room_ids:
        print("[FAIL] No room IDs supplied to --preview-room", file=sys.stderr)
        return 1

    room_to_style: dict[int, tuple[int, dict]] = {}
    for sid, style in enumerate(styles, 1):
        for r in style["rooms"] + style["more_rooms"]:
            room_to_style[r] = (sid, style)

    z3ed = None if a.no_z3ed else oracle_render.resolve_tool(a.z3ed or os.getenv("YAZE_Z3ED"))
    flags = []
    binding = None
    if z3ed:
        oracle_render.check_capabilities(z3ed, "dungeon-render")
        if oracle_render.native_rom(rom_path):
            project, _ = oracle_render.matched_project(rom_path, a.project_context)
            flags.append(f"--project-context={project}")
            binding = {"project": str(project), "project_sha256": oracle_render.digest(project)}
        binding = dict(binding or {}, z3ed=str(z3ed), cli_sha256=oracle_render.digest(z3ed),
                       rom_sha256=oracle_render.digest(rom_path))
        if a.graphics_entrance:
            flags.append(f"--graphics-entrance={a.graphics_entrance}")
    panel_size = a.panel_size
    sidebar_w = 340
    gap = 12
    f_hdr = _load_font(15)
    f_sub = _load_font(12)
    f_mono = _load_font(11)

    rows_imgs = []
    summary = []

    with tempfile.TemporaryDirectory(prefix="oos-abyss-preview-") as td:
        tdir = Path(td)
        for rid in room_ids:
            bs, pid = gw.room_blockset_palette(rom, rid)
            slots = gw.effective_slots(rom, bs)[:7]
            st_pair = room_to_style.get(rid)
            if st_pair is not None:
                sid, style = st_pair
                sname = style["name"]
                centry = cov_styles[sname]
                pal_words = [int(w, 16) for w in centry["palette_words"]]
                sheet_lz2: dict[int, bytes] = {}
                slot_stats = []
                total_donor = 0
                total_fallback = 0
                for slot_idx, s in enumerate(slots):
                    shex = f"{s:02X}"
                    sinfo = centry["sheets"].get(shex, {})
                    if isinstance(sinfo, dict):
                        remapped = bool(sinfo.get("remapped", True))
                        d_cnt = len(sinfo.get("donor_chars", []))
                        f_cnt = int(sinfo.get("posterized_chars", 0))
                    else:
                        remapped, d_cnt, f_cnt = False, 0, 0
                    total_donor += d_cnt
                    total_fallback += f_cnt
                    if remapped:
                        stem = sinfo.get("stream", f"{sname}.{shex}")
                        sheet_lz2[s] = (out_dir / f"{stem}.lz2").read_bytes()
                    slot_stats.append({
                        "slot": slot_idx,
                        "sheet": shex,
                        "remapped": remapped,
                        "donor_chars": d_cnt,
                        "fallback_chars": f_cnt,
                    })
            else:
                sid, sname = 0, "vanilla"
                pal_words = gw.palette(rom, pid)
                sheet_lz2 = {}
                slot_stats = [
                    {"slot": i, "sheet": f"{s:02X}", "remapped": False, "donor_chars": 0, "fallback_chars": 64}
                    for i, s in enumerate(slots)
                ]
                total_donor, total_fallback = 0, len(slots) * 64

            if z3ed is not None:
                v_png = tdir / f"v_{rid:03X}.png"
                g_png = tdir / f"g_{rid:03X}.png"
                _render_room_z3ed(z3ed, rom_path, rid, v_png, flags)
                if sid > 0:
                    _render_room_z3ed(z3ed, rom_path, rid, g_png,
                                      [*flags, f"--abyss-dir={out_dir}", f"--abyss-style={sname}"])
                else:
                    shutil.copy(v_png, g_png)
                im_vanilla = Image.open(v_png).convert("RGB").resize((panel_size, panel_size), Image.NEAREST)
                im_gbc = Image.open(g_png).convert("RGB").resize((panel_size, panel_size), Image.NEAREST)
                render_mode = "z3ed"
            else:
                v_pal = gw.palette(rom, pid)
                im_vanilla = _render_sheet_strip_fallback(rom, slots, v_pal, {}).resize((panel_size, panel_size), Image.NEAREST)
                im_gbc = _render_sheet_strip_fallback(rom, slots, pal_words, sheet_lz2).resize((panel_size, panel_size), Image.NEAREST)
                render_mode = "sheet-fallback"

            row_h = panel_size + 28
            row_w = panel_size * 2 + sidebar_w + gap * 2
            row_canvas = Image.new("RGB", (row_w, row_h), (24, 24, 30))
            draw = ImageDraw.Draw(row_canvas)
            draw.text((4, 6), f"Room ${rid:03X}  BEFORE: Vanilla SNES (b{bs}/p{pid})", fill=(215, 220, 235), font=f_sub)
            draw.text(
                (panel_size + gap + 4, 6),
                f"AFTER: GBC '{sname}' (style #{sid}, $7EF3CA==$40)",
                fill=(130, 235, 165) if sid else (235, 180, 110),
                font=f_sub,
            )
            row_canvas.paste(im_vanilla, (0, 26))
            row_canvas.paste(im_gbc, (panel_size + gap, 26))

            sx = panel_size * 2 + gap * 2
            draw.rectangle((sx, 26, row_w - 2, row_h - 2), fill=(18, 19, 25), outline=(60, 64, 78))
            y = 34
            draw.text((sx + 10, y), f"Room 0x{rid:03X}  ->  {sname} (#{sid})", fill=(255, 255, 255), font=f_sub)
            y += 20
            draw.text((sx + 10, y), f"Header: b{bs} / p{pid}  |  Renderer: {render_mode}", fill=(180, 190, 210), font=f_mono)
            y += 16
            draw.text((sx + 10, y), "Gate: $7EF3CA == $40 (LW $00 / SW $80 = SNES)", fill=(160, 210, 255), font=f_mono)
            y += 20
            tot = max(1, total_donor + total_fallback)
            donor_pct = (100.0 * total_donor) / tot
            draw.text(
                (sx + 10, y),
                f"Coverage: {total_donor} donor / {total_fallback} fallback ({donor_pct:.1f}%)",
                fill=(255, 235, 140),
                font=f_mono,
            )
            y += 18
            # Coverage bar
            bar_w = sidebar_w - 22
            donor_w = int(bar_w * total_donor / tot)
            draw.rectangle((sx + 10, y, sx + 10 + bar_w, y + 10), fill=(70, 75, 95))
            if donor_w > 0:
                draw.rectangle((sx + 10, y, sx + 10 + donor_w, y + 10), fill=(75, 200, 120))
            y += 18
            draw.text((sx + 10, y), "Slot Sheet Mode    Donor  Fallback", fill=(160, 170, 190), font=f_mono)
            y += 15
            for ss in slot_stats:
                mode_lbl = "REMAP " if ss["remapped"] else "PASS  "
                col_fill = (130, 230, 155) if ss["donor_chars"] else ((180, 200, 240) if ss["remapped"] else (150, 155, 170))
                draw.text(
                    (sx + 10, y),
                    f"  {ss['slot']}   ${ss['sheet']}  {mode_lbl}  {ss['donor_chars']:3d}     {ss['fallback_chars']:3d}",
                    fill=col_fill,
                    font=f_mono,
                )
                y += 15

            if sid > 0:
                y += 8
                draw.text((sx + 10, y), "GBC Palette Rows 2-7 (shades 1-7):", fill=(180, 190, 210), font=f_mono)
                y += 16
                for pr in range(3):
                    for col_idx, row_off in enumerate((pr, pr + 3)):
                        base_x = sx + 10 + col_idx * 160
                        draw.text((base_x, y + 1), f"r{row_off+2}:", fill=(170, 175, 195), font=f_mono)
                        for ci in range(7):
                            rgb = _bgr555_to_rgb(pal_words[row_off * 15 + ci])
                            bx = base_x + 24 + ci * 18
                            draw.rectangle((bx, y, bx + 15, y + 12), fill=rgb, outline=(45, 45, 55))
                    y += 16

            rows_imgs.append(row_canvas)
            summary.append({
                "room": f"0x{rid:03X}",
                "style_id": sid,
                "style": sname,
                "blockset": bs,
                "palette": pid,
                "renderer": render_mode,
                "donor_chars": total_donor,
                "fallback_chars": total_fallback,
                "donor_pct": round(donor_pct, 1),
                "slots": slot_stats,
            })

    title_h = 34
    sheet_w = max(r.width for r in rows_imgs) + 2 * gap
    sheet_h = title_h + sum(r.height for r in rows_imgs) + gap * (len(rows_imgs) + 1)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 15, 20))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (gap, 10),
        f"Eon Abyss GBC Interiors Preview ({len(room_ids)} room{'s' if len(room_ids) != 1 else ''}) — Vanilla SNES vs GBC ($7EF3CA == $40)",
        fill=(255, 255, 255),
        font=f_hdr,
    )
    y = title_h + gap
    for rimg in rows_imgs:
        sheet.paste(rimg, (gap, y))
        y += rimg.height + gap

    out_png = Path(a.out) if a.out else Path(f"/tmp/abyss_gbc_preview_{'_'.join(f'{r:03X}' for r in room_ids)}.png")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    print(json.dumps({"out": str(out_png), "render_binding": binding, "rooms": summary}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="Verify checked-in .txt/.lz2/abyss_gbc.asm match styles.json")
    ap.add_argument("--preview-room", action="append", default=[], metavar="ROOM_ID[,ROOM_ID...]",
                    help="Render vanilla SNES vs GBC contact sheet for one or more hex room IDs")
    ap.add_argument("--rom", default=str(REPO / "Roms/oos168x.sfc"), help="Read-only ROM path")
    ap.add_argument("--donor", help="Prebuilt gbc_interiors donor directory")
    ap.add_argument("--oracles-disasm", help="Local oracles-disasm checkout for disasm-backed donor recipes")
    ap.add_argument("--sodacoma", help="Local SodaComa New Tileset (v2) directory for png_grid donor recipes")
    ap.add_argument("--styles", help="Override path to styles.json (default: <out-dir>/styles.json)")
    ap.add_argument("--out-dir", default=str(OUT), help="Output/checked-in abyss_gbc directory")
    ap.add_argument("--out", help="Output PNG path for --preview-room")
    ap.add_argument("--z3ed", help="Explicit z3ed binary path for --preview-room")
    ap.add_argument("--project-context", type=Path, help="Matching project descriptor for a scratch ROM preview")
    ap.add_argument("--graphics-entrance", help="Regular entrance used for both room views")
    ap.add_argument("--no-z3ed", action="store_true", help="Render a labeled diagnostic sheet strip")
    ap.add_argument("--panel-size", type=int, default=320, help="Square pixel size of each room render panel")
    ap.add_argument("--diagonal", choices=sorted(DIAGONAL_STYLES), default=None)
    ap.add_argument("--deep", choices=sorted(DEEP_STYLES), default=None)
    ap.add_argument("--stairs", choices=sorted(STAIR_STYLES), default=None)
    ap.add_argument("--only-styles", default=None,
                    help="Comma-separated style names to rebuild while preserving existing streams for other styles")
    ap.add_argument("--only-sheets", default=None,
                    help="Comma-separated hex sheet IDs (e.g. EB) to rebuild within --only-styles while preserving other sheets")
    return ap


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    mode = None
    if raw_argv and raw_argv[0] in ("build", "check", "preview-room"):
        mode = raw_argv.pop(0)
    ap = build_parser()
    a = ap.parse_args(raw_argv)

    if mode == "check" or a.check:
        # Only run full ROM rebuild check if --rom was explicitly supplied
        if "--rom" not in raw_argv and not any(tok.startswith("--rom=") for tok in raw_argv):
            a.rom = None
        return cmd_check(a)
    if mode == "preview-room" or a.preview_room:
        return cmd_preview_room(a)
    if mode == "build":
        return cmd_build(a)
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
