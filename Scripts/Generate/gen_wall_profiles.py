#!/usr/bin/env python3
"""Per-dungeon wall-profile tables for Dungeons/wall_profile_selector.asm.

Authoring is per dungeon: Dungeons/Data/wall_profiles/wall_profiles.json lists
profiles (id + word file + optional kit) and groups (a dungeon, or a named room
group such as the Glacia estate interiors) that bind a room list to one
profile. The output is the same per-room ($A0) lookup table the selector reads.

A kit (Dungeons/Data/kits/<kit>.kit.json) registers the graphics that belong to
one accepted wall set: its private blockset row (slot sheets copied into new
global sheets), its private BG palette (a copy of the rooms' palette with the
kit's words spliced in), the char remap applied to the profile words, and the
tile types of the relocated chars. A kit without a private row or palette is a
registry entry only (words-only, or already in the base ROM).
A kit may also list room_sheets: one room loads a new stream in place of one
row sheet (slot 3-6), with no profile, row or palette (e.g. D1 $5B giant props).
Collision for what the room draws from it comes from its objects (OOSO grids).

Steps:
  extract      read one profile's class words from a candidate ROM into
               Dungeons/Data/wall_profiles/<profile>.words.json (needs the ROM).
  extract-kit  read one kit (class words, glyphs, tile types, palette) from a
               candidate ROM and fit it into a private row (needs the ROM).
  build        wall_profiles.json + *.words.json + *.kit.json ->
               wall_profiles.asm + kits.asm + kit sheet streams (no ROM).
               --check fails if any committed output is stale.

A class is one wall object whose drawer reads a fixed 5/8/12/16-word span from
RoomDrawObjectData ($00:9B52 + offset). The selector supports exactly CLASSES.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import struct
import sys
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DATA_DIR = REPO / "Dungeons/Data/wall_profiles"
CONFIG = DATA_DIR / "wall_profiles.json"
OUT_ASM = DATA_DIR / "wall_profiles.asm"
KITS_DIR = REPO / "Dungeons/Data/kits"
KITS_ASM = KITS_DIR / "kits.asm"

SUB1 = [0x061, 0x062, 0x001, 0x002, 0x063, 0x064, 0x003, 0x004,
        0x03A, 0x03B, 0x076, 0x077, 0x081, 0x082]
SUB2 = list(range(0x100, 0x110))
DIAG = list(range(0x009, 0x015))  # 5-word diagonal columns, appended last
CARPET_TRIM = [0x034, 0x071]
EXTRA_WALL_PROPS = [0x05D, 0x090, 0x091, 0x0B6, 0x0B7, 0x0E1]
# Classes a words.json authors (and extract reads from a candidate ROM).
AUTHORED_CLASSES = SUB1 + SUB2 + DIAG + CARPET_TRIM + EXTRA_WALL_PROPS
# Both-BG ("bottom") diagonals $015-$020 share the 5-word column layout and char
# roles of $009-$014; build derives their words from the same-orientation top
# diagonal ($015 <- $009 ... $020 <- $014) so kit rooms never draw vanilla words
# over kit chars (scawful 2026-11-30 "fix diagonals first", rust-red $10E/$0E3).
DIAG_BOTH = list(range(0x015, 0x021))
DIAG_BOTH_FROM = {o: o - 0x00C for o in DIAG_BOTH}
# Vanilla $015-$020 words (wall-face chars $49/$4A/$4B/$9C + fill $AB). "diag_both": "face"
# keeps these chars and flips and recolours them to "diag_both_pal", for kits that
# redraw $49/$4A/$4B/$9C/$AB as their own diagonal wall face (D3 Kalyxo, 2026-11-30).
DIAG_BOTH_VANILLA = {
    0x015: [0x0849, 0x084A, 0x084B, 0x089C, 0x18AB],
    0x016: [0x98AB, 0x889C, 0x884B, 0x884A, 0x8849],
    0x017: [0x4849, 0x484A, 0x484B, 0x489C, 0x58AB],
    0x018: [0xD8AB, 0xC89C, 0xC84B, 0xC84A, 0xC849],
}
for _o in range(0x019, 0x021):
    DIAG_BOTH_VANILLA[_o] = DIAG_BOTH_VANILLA[0x015 + (_o - 0x015) % 4]


DIAG_BOTH_CHARS = (0x049, 0x04A, 0x04B, 0x09C, 0x0AB)  # void-to-floor order (cells j=3..7)


def diag_both_face(obj: int, pal: int | list[int]) -> list[int]:
    """Vanilla bottom-diagonal words for obj, recoloured to palette pal (0-7), or per char
    when pal lists 5 palettes in DIAG_BOTH_CHARS order (void side first)."""
    pals = pal if isinstance(pal, list) else [pal] * 5
    return [(w & ~0x1C00) | (pals[DIAG_BOTH_CHARS.index(w & 0x3FF)] << 10) for w in DIAG_BOTH_VANILLA[obj]]


# Wall columns $005/$006/$065/$066 (8 words, the Nx4 / 4x2 layout of $001/$002/
# $061/$062). Rooms use them as door-flank columns: one row/column sticks out past
# the wall into the ceiling. Kits never author them, so in a kit room that outer
# line drew stray vanilla pieces (dark/light stubs, blue caps) above or below the
# wall (scawful 2026-11-30: fix leftover vanilla pieces systematically). A profile
# with "column_caps": "blank" keeps the vanilla column words and draws the outer
# line with the ceiling word $3C15 (the $0C0 / diagonal-ceiling fill). Kits whose
# columns are real decor (D1 heads, D2 pillars, D8 statues) leave it unset.
WALL_COLUMNS_VANILLA = {
    0x005: ([0x0950, 0x0960, 0x0940, 0x0970, 0x4950, 0x4960, 0x4940, 0x4970], (0, 4)),
    0x006: ([0x8970, 0x8940, 0x8960, 0x8950, 0xC970, 0xC940, 0xC960, 0xC950], (3, 7)),
    0x065: ([0x0951, 0x0961, 0x0941, 0x0971, 0x8951, 0x8961, 0x8941, 0x8971], (0, 4)),
    0x066: ([0x4971, 0x4941, 0x4961, 0x4951, 0xC971, 0xC941, 0xC961, 0xC951], (3, 7)),
}
CEILING_WORD = 0x3C15
WALL_COLUMNS = list(WALL_COLUMNS_VANILLA)
CLASSES = AUTHORED_CLASSES + DIAG_BOTH + WALL_COLUMNS  # keep existing class indices stable (append only)
ROOM_COUNT = 0x150
OOSR2_ROOM_BASE = 0x140
OOSR2_ROOM_HEADERS = 0x22FE00
OBJ_TABLE_PC = 0x1B52  # PC of $00:9B52 (RoomDrawObjectData) in a headerless LoROM

MAIN_GROUPS = 0x00E073     # 8 sheets per main blockset ($0AA1)
AA2_ROWS = 0x00DD97        # 4 sheets (slots 3-6) per secondary blockset row ($0AA2)
TILE_TYPES = 0x0E9659      # UnderworldTileTypes (chars 0-$13F, then $1C0-$1FF)
PAL_DATA, PAL_INDEX = 0x1BD734, 0x1BEC4B
PAL_SETS = 0x0ED460        # 4 bytes per palette set; byte 0 = BG palette id*2
PAL_WORDS = 90
ROOM_HEADERS = 0x228000    # dw per room; header = $220000|word
DOOR_OFFSETS = (0x00CD9E, 0x00CF44)  # DoorGFXDataOffset_* + DoorAnimGFXDataOffset_*
# Main groups that Oracle ASM rewrites after the base ROM (asar read1 sees the base bytes):
# Dungeons/sky_tower_graphics.asm sets group $08 (entrances $29 Sky, $81 S1 Wisdom) from
# $61/$01/$10 to $0A/$01/$E8. Kit sheets name the runtime sheet; the build asserts the base.
MAIN_GROUP_REWRITES = {0x08: ((0x61, 0x01, 0x10), (0x0A, 0x01, 0xE8))}
FANCY_EXIT_BLOCK = (0x00C1A8, 80)  # obj2656: south fancy dungeon exit, 10 words x 8 rows
OBJ_PTR_LOAD = 0x01874B  # LDA.l RoomData_ObjectDataPointers+0,X (operand = the table)

# Private ids. Rows $17-$1C and palette ids $1A/$22/$24/$26 are unused by
# ordinary room headers. Verify both the editable input (kits.asm assertions)
# and the compiled ROM (verify-rom), since source can replace palette sets.
# $1C belongs to Sky; $28 is outside the UW offset table, not another palette.
KIT_ROW0 = 0x17
PRIVATE_ROWS = {0x17: (0x09, 0x00, 0x24, 0x1B), 0x18: (0x08, 0x00, 0x22, 0x1B),
                0x19: (0x09, 0x00, 0x25, 0x1B), 0x1A: (0x09, 0x00, 0x26, 0x1B),
                0x1B: (0x0A, 0x00, 0x27, 0x1D),
                0x1C: (0x09, 0x00, 0x28, 0x1E)}
PRIVATE_PALETTES = {0x1A: 0x0924, 0x22: 0x0BF4, 0x24: 0x0CA8, 0x26: 0x0D5C}
KIT_SHEETS = frozenset(range(0xF3, 0xFF)) - {0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA, 0xFB, 0xFC}  # $F5 is Sky slot 1; $F6 is the map $22 pit sheet; $F7/$F8 are the Abyss $63 windmill; $F9 is the Shrine of Power door 5 sheet; $FA-$FC are Lyra/Tail OW sheets; $F3/$F4 remain Glacia-owned.
KIT_SHEET_ORG, KIT_SHEET_END = 0x458000, 0x45C000
SYNC_STYLE_ORG, SYNC_STYLE_END = 0x62C800, 0x62D800
WSR3_BANK_ORG, WSR3_BANK_END = 0x62DD80, 0x630000
REMAP_BANK_ORG, REMAP_BANK_END = 0x638000, 0x63AA00
WALLSEL_DATA_ORG, WALLSEL_DATA_END = 0x63B000, 0x640000
SLOT_TABLE_ORG, SLOT_TABLE_END = 0x68C000, 0x68F000
SYNC_BANK_ORG, SYNC_BANK_END = 0x64A000, 0x64C000
STREAM_BANK_RANGES: dict[int, tuple[tuple[int, int], ...]] = {
    # Keys group kits by their `stream_bank`; ranges are absolute (streams are `dl`-addressed),
    # so a group may live outside its key bank. Every range ends before the next ASM owner:
    # check_org_overlap.py must stay clean (byte spans, not just org starts).
    0x45: ((KIT_SHEET_ORG, 0x45B100),),  # $45B100.. = D8 spire + HoS DFR1 door tables
    # $60C000..$60C3FF = Beta1 unlock rules (beta1_temp_unlocks.asm asserts <= $60C400);
    # $60C400..$60E0FF = $71 slice 0; $60F300.. = D2 tail DFR1 door table.
    # D2 overflow shares the free gap after GoronCast (goron_villager_cast.asm asserts <= $649300).
    0x60: ((0x60E100, 0x60F300), (0x649300, 0x649900)),
    0x62: ((WSR3_BANK_ORG, WSR3_BANK_END),),
    # $63AA00..$63AFFF = S3 Courage DFR1 door table (build_wave2a_kits.py).
    # Overflow spills into WallSel-owned tails: $62D900..$62DF80 (after RoomSyncStyle),
    # $60FA00..$610000 (after D2 tail DFR1), $6FF9A0..$700000 (after D4 Zora DFR1).
    0x63: ((REMAP_BANK_ORG, 0x63AA00), (0x62D800, 0x62DD80), (0x60FA00, 0x610000), (0x6FF9A0, 0x700000)),
    0x64: ((SYNC_BANK_ORG, SYNC_BANK_END),),
    0x65: ((0x65A000, 0x65AA40), (0x65F000, 0x660000)),  # $65AA40.. = graveyard DFR1 table
    0x66: ((0x669C00, 0x66A700),),  # $66A700..$66BFFF = caves/LW/Jabu/Triforce DFR1 tables
    0x6F: ((0x6FD000, 0x6FF300),),  # $6FF300.. = D4 Zora DFR1 table
    # Reserved, never stream here: $64C000..$64FFFF and $67C000..$67FFFF (OOST tile16, editor-owned,
    # Overworld/abyss_tile16_bank.asm), $6DE000..$6DFFFF (Track 5 Lane B, Data/resource_claims.json),
    # $72F000.. (Sheet AC/AD) and $73D000..$73DFFF (OOSD doors).
    # $70B400..$70F51B = King Dodongo 4BPP, so the $70 group streams from the unused Bank $41 tail
    # after the DW map + DMAOwMap code (Overworld/world_map.asm asserts <= $41D800).
    0x70: ((0x41D800, 0x420000),),
    # $719800..$71B2B2 = Kydrog 4BPP, so slice 0 (D3, pinned) streams from the Bank $60 gap.
    # Slice 2 = D7 ship furniture copies of $23/$1C (pinned), after Mermaid form code
    # (Masks/mermaid_form.asm asserts <= $71F700).
    0x71: ((0x60C400, 0x60E100), (0x71C000, 0x71D600), (0x71F700, 0x720000)),
    # $72C800..$72CC41 = abyss_gbc.asm; $72E600.. = S1/S2/D3-throne DFR1 tables;
    # overflow continues in the Bank $64 gap after the D2 overflow slice.
    0x72: ((0x72C000, 0x72C800), (0x72CC80, 0x72E600), (0x649900, 0x64A000)),
    # Bank $74: $74D280..$74DCFF = Minecart4Bpp (Sprites/Objects/minecart_4bpp.asm asserts its end),
    # $74F800..$74FFFF = D1 grotto DFR1 door art (d1_grotto_door_patterns.asm).
    0x74: ((0x74DD00, 0x74F800),),
    # Bank $44 tail after the WallSel selector code (wall_profile_selector.asm asserts <= $44F700).
    # Room-only sheets name it per entry (room_sheets[].stream_bank), e.g. the D4 $0037 carpet.
    0x44: ((0x44F700, 0x450000),),
    # Bank $FE tail after D8 boss_bank_tails (asserts <= $FEF600): Wing 3 Ranch Slot 5 furniture/hay/pantry.
    0xFE: ((0xFEF600, 0xFF0000),),
}
SYNC_ONLY_STREAM_BANKS = frozenset({0x64})
VERDICTS = ("routed", "partial", "words_only", "in_base")


def span_words(obj: int) -> int:
    if obj in CARPET_TRIM:
        return 1  # Both repeat the single native carpet trim word.
    if 0x009 <= obj <= 0x020:
        return 5  # Diagonal columns read only RoomDrawObjectData+0 through +8.
    if obj in (0x03A, 0x03B, 0x076, 0x077, 0x081, 0x082):
        return 12
    return 16 if obj >= 0x100 else 8


def rom_word(d: bytes, pc: int) -> int:
    return struct.unpack_from("<H", d, pc)[0]


def obj_offset(d: bytes, obj: int) -> int:
    if obj < 0x100:
        return rom_word(d, 0x8000 + obj * 2)          # $01:8000 subtype-1 table
    return rom_word(d, 0x83F0 + (obj - 0x100) * 2)   # $01:83F0 subtype-2 table


def sha8(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:8]


def snes_pc(a: int) -> int:
    return ((a >> 16) & 0x7F) * 0x8000 + (a & 0x7FFF)


def hx(v) -> int | None:
    """'0x0B' / '$0B' / '0B' / int -> int; None stays None."""
    if v is None or isinstance(v, int):
        return v
    s = str(v).strip().lstrip("$")
    return int(s[2:] if s.lower().startswith("0x") else s, 16)


def class_words(d: bytes, base: bytes, obj: int) -> list[int]:
    pc = OBJ_TABLE_PC + obj_offset(base, obj)
    return [rom_word(d, pc + 2 * k) for k in range(span_words(obj))]


def room_header(d: bytes, room: int) -> int:
    if room >= OOSR2_ROOM_BASE:
        return snes_pc(0x220000 | rom_word(d, snes_pc(OOSR2_ROOM_HEADERS) + (room - OOSR2_ROOM_BASE) * 2))
    return snes_pc(0x220000 | rom_word(d, snes_pc(ROOM_HEADERS) + room * 2))


def room_blockset_palette(d: bytes, room: int) -> tuple[int, int]:
    h = room_header(d, room)
    return d[h + 2], d[snes_pc(PAL_SETS) + d[h + 1] * 4]


def effective_slots(d: bytes, blockset: int) -> list[int]:
    """Global sheet per slot 0-7 with main group = header blockset (editor view)."""
    m = list(d[snes_pc(MAIN_GROUPS) + blockset * 8:][:8])
    row = d[snes_pc(AA2_ROWS) + blockset * 4:][:4]
    for i, s in enumerate(row):
        if s:
            m[3 + i] = s
    return m


def tile_type(d: bytes, c: int) -> int | None:
    if c < 0x140:
        return d[snes_pc(TILE_TYPES) + c]
    if c >= 0x1C0:
        return d[snes_pc(TILE_TYPES) + c - 0x80]
    return None  # $140-$1BF: per-blockset custom attributes


def palette(d: bytes, pid: int) -> list[int]:
    off = rom_word(d, snes_pc(PAL_INDEX) + pid)
    return [rom_word(d, snes_pc(PAL_DATA) + off + 2 * i) for i in range(PAL_WORDS)]


def door_chars(base: bytes) -> set[int]:
    out = set()
    for p in range(snes_pc(DOOR_OFFSETS[0]), snes_pc(DOOR_OFFSETS[1]), 2):
        for k in range(12):
            out.add(rom_word(base, OBJ_TABLE_PC + rom_word(base, p) + 2 * k) & 0x3FF)
    # The south "fancy dungeon exit" (door types $0A/$0C, $01:A9DB/$01:AA01) draws a
    # fixed 10x8 block obj2656 through RoomDraw_SomeBigDecors, not the offset tables.
    first, count = FANCY_EXIT_BLOCK
    for k in range(count):
        out.add(rom_word(base, snes_pc(first) + 2 * k) & 0x3FF)
    return out


def _decode_d4_fallback_13(data: bytes, pos: int) -> int:
    fallback = data[pos:pos + 13]
    if (
        len(fallback) != 13
        or fallback[0] != 0xBF
        or fallback[4:7] != bytes.fromhex("85 B8 BF")
        or fallback[10:] != bytes.fromhex("85 B7 6B")
    ):
        raise ValueError("unsupported compiled D4 fallback")
    table = int.from_bytes(fallback[7:10], "little")
    if int.from_bytes(fallback[1:4], "little") != table + 1:
        raise ValueError("compiled D4 fallback pointer operands disagree")
    return table


def _decode_d4_fallback(data: bytes, pos: int) -> int:
    """Decode D4Water_SelectObjects.original (inline or JML OOSR2_SelectObjects)."""
    if pos < len(data) and data[pos] == 0xBF:
        return _decode_d4_fallback_13(data, pos)
    if pos + 4 <= len(data) and data[pos] == 0x5C:
        target = int.from_bytes(data[pos + 1:pos + 4], "little")
        if target & 0xFFFF < 0x8000 or (target >> 16) & 0x7F >= 0x7E:
            raise ValueError("unsupported compiled D4 fallback target")
        tp = snes_pc(target)
        if tp + 36 > len(data):
            raise ValueError("unsupported compiled D4 fallback target")
        if (
            data[tp:tp + 10] != bytes.fromhex("E0 C0 03 90 12 E0 F0 03 B0 0D")
            or data[tp + 10] != 0xBF
            or data[tp + 14:tp + 17] != bytes.fromhex("85 B8 BF")
            or data[tp + 20:tp + 23] != bytes.fromhex("85 B7 6B")
            or int.from_bytes(data[tp + 11:tp + 14], "little") != int.from_bytes(data[tp + 17:tp + 20], "little") + 1
        ):
            raise ValueError("unsupported compiled OOSR2_SelectObjects dispatch")
        return _decode_d4_fallback_13(data, tp + 23)
    raise ValueError("unsupported compiled D4 fallback")


def room_object_table(data: bytes, rooms: list[int]) -> int:
    """Read the vanilla table or the qualified D4 fallback, never its NOP operand.

    Same exact compiled dispatch shapes as Yaze room.cc's GetObjectPointerTablePc
    (including OOSR v2 JML OOSR2_SelectObjects). D4 state rooms need state-specific
    inspection; a kit claiming one is refused instead of silently using its fallback.
    """
    op = snes_pc(OBJ_PTR_LOAD)
    if data[op] == 0xBF:
        table = int.from_bytes(data[op + 1:op + 4], "little")
    else:
        hook, dispatcher = snes_pc(0x018745), snes_pc(0x508000)
        if data[hook:hook + 12] != bytes.fromhex("22 00 80 50 EA EA EA EA EA EA EA EA"):
            raise ValueError("unsupported compiled room-object loader")
        layouts = (
            ("AF A0 00 7E C9 25 00 F0 12 C9 37 00 F0 35", {0x25, 0x37}),
            ("AF A0 00 7E C9 25 00 F0 17 C9 26 00 F0 3A C9 37 00 F0 59", {0x25, 0x26, 0x37}),
            ("AF A0 00 7E C9 25 00 F0 0E C9 26 00 F0 31 C9 37 00 F0 50", {0x25, 0x26, 0x37}),
            # Wave-5: + CMP #$0036 / BEQ .center_pool -> D4LivingWater_SelectRoom
            ("AF A0 00 7E C9 25 00 F0 1C C9 26 00 F0 3F C9 37 00 F0 5E C9 36 00 F0 75",
             {0x25, 0x26, 0x36, 0x37}),
        )
        for prefix, state_rooms in layouts:
            signature = bytes.fromhex(prefix)
            if data[dispatcher:dispatcher + len(signature)] != signature:
                continue
            if set(rooms) & state_rooms:
                raise ValueError("kit floor ownership requires D4 state-specific room inspection")
            table = _decode_d4_fallback(data, dispatcher + len(signature))
            break
        else:
            raise ValueError("unsupported compiled D4 dispatch")
    if table & 0xFFFF < 0x8000 or table >> 16 & 0x7F >= 0x7E or snes_pc(table) + ROOM_COUNT * 3 > len(data):
        raise ValueError("room-object pointer table is outside ROM")
    return table


def _d4_state_room_pointers(data: bytes) -> tuple[int, dict[int, list[int]]]:
    """Decode D4Water_SelectObjects ($50:8000) to inspect all water-state room pointers."""
    hook, disp = snes_pc(0x018745), snes_pc(0x508000)
    if len(data) < disp + 128 or data[hook:hook + 12] != bytes.fromhex("22 00 80 50 EA EA EA EA EA EA EA EA"):
        raise ValueError("kit floor ownership requires D4 state-specific room inspection")

    legacy_prefix = bytes.fromhex("AF A0 00 7E C9 25 00 F0 17 C9 26 00 F0 3A C9 37 00 F0 59")
    oosr2_prefix = bytes.fromhex("AF A0 00 7E C9 25 00 F0 0E C9 26 00 F0 31 C9 37 00 F0 50")
    # Wave-5 living-water: same 25/26/37 handlers + CMP #$0036 / JML SelectRoom.
    living_prefix = bytes.fromhex(
        "AF A0 00 7E C9 25 00 F0 1C C9 26 00 F0 3F C9 37 00 F0 5E C9 36 00 F0 75"
    )
    if data[disp:disp + len(legacy_prefix)] == legacy_prefix:
        prefix = legacy_prefix
        dam, res, spill = disp + 32, disp + 72, disp + 108
        spill_jmp_original = bytes.fromhex("C2 20 4C 13 80")
    elif data[disp:disp + len(oosr2_prefix)] == oosr2_prefix:
        prefix = oosr2_prefix
        dam, res, spill = disp + 23, disp + 63, disp + 99
        spill_jmp_original = bytes.fromhex("C2 20 4C 13 80")
    elif data[disp:disp + len(living_prefix)] == living_prefix:
        prefix = living_prefix
        dam, res, spill = disp + 0x25, disp + 0x4D, disp + 0x71
        # .original moved +5 bytes for the #$0036 compare/branch.
        spill_jmp_original = bytes.fromhex("C2 20 4C 18 80")
    else:
        raise ValueError("kit floor ownership requires D4 state-specific room inspection")

    table = _decode_d4_fallback(data, disp + len(prefix))

    def decode_ptr_load(pos: int) -> int:
        # REP #$20; LDA.w #ptr>>8; STA.b $B8; LDA.w #ptr; STA.b $B7; RTL
        b = data[pos:pos + 13]
        if (
            len(b) != 13
            or b[0:3] != bytes.fromhex("C2 20 A9")
            or b[5:8] != bytes.fromhex("85 B8 A9")
            or b[10:13] != bytes.fromhex("85 B7 6B")
            or b[3] != b[9]
        ):
            raise ValueError("kit floor ownership requires D4 state-specific room inspection")
        return (b[4] << 16) | (b[3] << 8) | b[8]

    if (
        data[dam:dam + 12] != bytes.fromhex("E2 20 64 AD AF 11 F4 7E 29 04 F0 0D")
        or data[dam + 25:dam + 27] != bytes.fromhex("64 AD")
        or data[res:res + 10] != bytes.fromhex("E2 20 AF 11 F4 7E 29 04 F0 0D")
        or data[spill:spill + 10] != bytes.fromhex("E2 20 AF 11 F4 7E 29 10 D0 0D")
        or data[spill + 23:spill + 28] != spill_jmp_original
    ):
        raise ValueError("kit floor ownership requires D4 state-specific room inspection")

    orig_37_p = snes_pc(table + 3 * 0x37)
    orig_37 = int.from_bytes(data[orig_37_p:orig_37_p + 3], "little")
    state = {
        0x25: [decode_ptr_load(dam + 12), decode_ptr_load(dam + 27)],
        0x26: [decode_ptr_load(res + 10), decode_ptr_load(res + 23)],
        0x37: [decode_ptr_load(spill + 10), orig_37],
    }
    if prefix == living_prefix:
        # Flooded $036 stays on the ROM table; drained is SelectRoom's table hit.
        orig_36_p = snes_pc(table + 3 * 0x36)
        orig_36 = int.from_bytes(data[orig_36_p:orig_36_p + 3], "little")
        state[0x36] = [orig_36]
    return table, state


def floor_chars(base: bytes, rooms: list[int]) -> set[int]:
    """Chars of the two floor fills (RoomDraw_DrawFloors) of each room.

    Byte 0 of a room's object data holds floor 1 (high nibble, BG2) and floor 2
    (low nibble, BG1); each draws the 8 words at RoomDrawObjectData + nibble*16.
    z3ed object traces do not include these fills.
    """
    state_ptrs: dict[int, list[int]] = {}
    try:
        table = room_object_table(base, rooms)
    except ValueError as exc:
        if "D4 state-specific" not in str(exc):
            raise
        table, state_ptrs = _d4_state_room_pointers(base)
    out = set()
    for r in rooms:
        if r in state_ptrs:
            ptrs = state_ptrs[r]
        else:
            p = snes_pc(table + 3 * r)
            ptrs = [int.from_bytes(base[p:p + 3], "little")]
        for ptr_val in ptrs:
            b = base[snes_pc(ptr_val)]
            for f in (b >> 4, b & 0xF):
                for k in range(8):
                    out.add(rom_word(base, OBJ_TABLE_PC + f * 16 + 2 * k) & 0x3FF)
    return out


# ----------------------------------------------------------------- extract
def cmd_extract(a: argparse.Namespace) -> int:
    src_path, base_path = Path(a.rom), Path(a.base)
    src, base = src_path.read_bytes(), base_path.read_bytes()
    ref = Path(a.reference).read_bytes() if a.reference else None
    for o in AUTHORED_CLASSES:
        if obj_offset(src, o) != obj_offset(base, o):
            sys.exit(f"offset table differs from base for object {o:03X}; refusing")
    if obj_offset(base, 0x057) != obj_offset(base, 0x081):
        sys.exit("expected 057/081 to share an offset (057 stays excluded)")
    only = {int(x, 16) for x in a.classes.split(",")} if a.classes else None
    words: dict[str, list[str]] = {}
    for o in AUTHORED_CLASSES:
        if only is not None and o not in only:
            continue
        got = class_words(src, base, o)
        if ref is not None and got == class_words(ref, base, o):
            continue  # --reference: keep only classes the candidate changed
        words[f"{o:03X}"] = [f"${v:04X}" for v in got]
    doc = {
        "profile": a.name,
        "source_rom_sha256": hashlib.sha256(src).hexdigest(),
        "base_rom_sha256": hashlib.sha256(base).hexdigest(),
        "reference_rom_sha256": hashlib.sha256(ref).hexdigest() if ref is not None else None,
        "note": a.note or "",
        "classes": words,
    }
    out = DATA_DIR / f"{a.name}.words.json"
    out.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"{out.relative_to(REPO)}: {len(words)} classes, "
          f"{sum(len(v) for v in words.values())} words from {sha8(src_path)}")
    return 0


# ------------------------------------------------------------- extract-kit
# Fit one candidate's wall set into a private blockset row. Changed glyph
# chars of shared slots 0-2 move into free chars of a private copy of the
# slot-3 sheet (VRAM half rule: slots 0-3 share the high palette half), and
# the profile words are remapped to them. Shared sheets are never edited.
# A class is included only if all of its chars fit; the rest are recorded as
# blocked. Free = slot-3 chars no other object in the kit rooms draws (z3ed
# traces), no door or fancy exit draws, and the kit's own words do not keep
# in place. Room floor fills are not traced: --protect-floors keeps them too;
# without it a kit that replaces a floor char is reported as a warning.
def cmd_extract_kit(a: argparse.Namespace) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import sheet_codec
    from sheet_table import decomp, ptr
    C, T = Path(a.rom).read_bytes(), Path(a.base).read_bytes()
    O = Path(a.origin).read_bytes() if a.origin else None
    rooms = [int(x, 16) for x in a.rooms.split(",")]
    for o in AUTHORED_CLASSES:
        if obj_offset(C, o) != obj_offset(T, o):
            sys.exit(f"offset table differs from base for object {o:03X}; refusing")
    bps = {room_blockset_palette(T, r) for r in rooms}
    if len(bps) != 1:
        sys.exit(f"kit rooms use more than one blockset/palette in base: {sorted(bps)}")
    bs, pid = bps.pop()
    slots = effective_slots(T, bs)
    if effective_slots(C, bs) != slots:
        sys.exit("candidate and base load different sheets for the kit blockset; refusing")
    if T[snes_pc(AA2_ROWS) + bs * 4] != slots[3] or not slots[3]:
        # A $00 row byte shows the entrance's main-group sheet ($0AA1), which a
        # private row cannot copy reliably; build asserts the same rule.
        sys.exit("slot-3 row byte is $00 or disagrees with the effective sheet")

    cache: dict = {}

    def sheet(d: bytes, g: int) -> bytes:
        if (id(d), g) not in cache:
            cache[(id(d), g)] = decomp(d, ptr(d, g))[0]
        return cache[(id(d), g)]

    def glyph(d: bytes, c: int) -> bytes:
        return sheet(d, slots[c >> 6])[(c & 0x3F) * 24:][:24]

    def status(c_val, t_val, o_val) -> str:
        if O is None or t_val == o_val:
            return "edit"
        return "drift" if c_val == o_val else "conflict"

    # traced usage in the kit rooms
    usage: collections.Counter = collections.Counter()
    drawn_by: dict[int, set[int]] = collections.defaultdict(set)
    for r in rooms:
        doc = json.loads((Path(a.traces) / f"{r:03X}-traces.json").read_text())
        for case in doc["cases"]:
            o = int(case["object_id"], 16)
            usage[o] += 1
            for t in case["tiles"]:
                drawn_by[o].add(int(t["tile_id"], 16) & 0x3FF)

    blocked: list[dict] = []
    edit: dict[int, list[int]] = {}
    for o in AUTHORED_CLASSES:
        cw, tw = class_words(C, T, o), class_words(T, T, o)
        if cw == tw:
            continue
        st = status(cw, tw, class_words(O, T, o) if O else None)
        if st != "edit":
            blocked.append({"item": f"class {o:03X}",
                            "reason": f"{st}: the base changed these words after the candidate"})
            continue
        edit[o] = cw

    doors = door_chars(T)
    floors = floor_chars(T, rooms)
    drawn = set(doors) | (floors if a.protect_floors else set())
    traced = set()
    for o, chars in drawn_by.items():
        if o not in edit:
            traced |= chars
    drawn |= traced
    for o in edit:  # base words of edited classes: keep them drawable (conservative)
        drawn |= {w & 0x3FF for w in class_words(T, T, o)}
    keep3 = {w & 0x3FF for ws in edit.values() for w in ws if 0xC0 <= (w & 0x3FF) < 0x100}

    def needed(o: int) -> tuple[list[int], list[int], str | None]:
        """(relocate, in_place, blocked reason) for one class."""
        rel, inplace = [], []
        for c in sorted({w & 0x3FF for w in edit[o]}):
            g_diff = glyph(C, c) != glyph(T, c)
            tc, tt = tile_type(C, c), tile_type(T, c)
            t_diff = tc != tt
            if not (g_diff or t_diff):
                continue
            if O is not None:
                if g_diff and status(glyph(C, c), glyph(T, c), glyph(O, c)) != "edit":
                    return [], [], f"char {c:03X} glyph changed in base after the candidate"
                if t_diff and status(tc, tt, tile_type(O, c)) != "edit":
                    return [], [], f"char {c:03X} tile type changed in base after the candidate"
            slot = c >> 6
            if slot <= 2:
                rel.append(c)
            elif slot == 3:
                (inplace if c not in drawn else rel).append(c)
            else:
                return [], [], f"char {c:03X} is in slot {slot}; slot 4-7 kit sheets are not implemented"
        return rel, inplace, None

    free = [c for c in range(0xC0, 0x100) if c not in drawn and c not in keep3]
    s3 = lambda cs: len({c for c in cs if 0xC0 <= c < 0x100})
    need_all = set()
    for o in edit:
        rel, _, why = needed(o)
        if not why:
            need_all |= set(rel)
    print(f"slot 3: {len(free)}/64 chars free; all {len(edit)} edited classes need {len(need_all)}. "
          f"Kept out: door+fancy exit {s3(doors)}, floor fill {s3(floors)}"
          f"{'' if a.protect_floors else ' (not protected)'}, other traced objects {s3(traced)}, "
          f"edited-class base words and kept chars {s3(drawn - set(doors) - floors - traced) + len(keep3 - drawn)}")
    order = sorted(edit, key=lambda o: (-usage[o], AUTHORED_CLASSES.index(o)))
    char_map: dict[int, int] = {}
    in_place: set[int] = set()
    included: list[int] = []
    for o in order:
        rel, inplace, why = needed(o)
        if why:
            blocked.append({"item": f"class {o:03X}", "reason": why})
            continue
        new = [c for c in rel if c not in char_map]
        if len(new) > len(free):
            blocked.append({"item": f"class {o:03X}",
                            "reason": f"budget: needs {len(new)} more slot-3 chars, {len(free)} free"})
            continue
        for c in new:
            char_map[c] = free.pop(0)
        in_place |= set(inplace)
        included.append(o)

    grid = sheet_codec.sheet_to_grid(sheet(T, slots[3]))
    for c, n in list(char_map.items()) + [(c, c) for c in sorted(in_place)]:
        g = sheet_codec.sheet_to_grid(sheet(C, slots[c >> 6]))
        tx, ty = (c & 0xF) * 8, ((c & 0x3F) >> 4) * 8
        nx, ny = (n & 0xF) * 8, ((n & 0x3F) >> 4) * 8
        for y in range(8):
            grid[ny + y][nx:nx + 8] = g[ty + y][tx:tx + 8]
    raw = sheet_codec.grid_to_sheet(grid)
    types = {}
    for c, n in list(char_map.items()) + [(c, c) for c in sorted(in_place)]:
        if tile_type(C, c) != tile_type(T, n):
            types[n] = tile_type(C, c)

    # What the selector cannot carry: other objects whose words or glyphs differ.
    if a.candidate_traces:
        carried = set(included)
        words_diff: dict[int, set[str]] = collections.defaultdict(set)
        glyph_diff: dict[int, set[int]] = collections.defaultdict(set)
        for r in rooms:
            tb = json.loads((Path(a.traces) / f"{r:03X}-traces.json").read_text())["cases"]
            tc = json.loads((Path(a.candidate_traces) / f"{r:03X}-traces.json").read_text())["cases"]
            if [c["object_id"] for c in tb] != [c["object_id"] for c in tc]:
                sys.exit(f"room {r:03X}: candidate and base object lists differ; trace the same rooms")
            for cb, cc in zip(tb, tc):
                o = int(cc["object_id"], 16)
                if o in carried:
                    continue
                wb = [t["tile_id"] for t in cb["tiles"]]
                wc = [t["tile_id"] for t in cc["tiles"]]
                if wb != wc:
                    words_diff[o].add(f"{r:03X}")
                # The kit sheet keeps base glyphs at every char other objects draw.
                for t in cc["tiles"]:
                    c = int(t["tile_id"], 16) & 0x3FF
                    if c < 0x200 and glyph(C, c) != glyph(T, c):
                        glyph_diff[o].add(c)
        for o in sorted(words_diff):
            blocked.append({"item": f"object {o:03X}",
                            "reason": "not a selector class: the candidate draws other words in rooms "
                                      + " ".join(sorted(words_diff[o]))})
        for o in sorted(set(glyph_diff) - set(words_diff)):
            blocked.append({"item": f"object {o:03X} glyphs",
                            "reason": "candidate changed chars " + " ".join(f"{c:03X}" for c in sorted(glyph_diff[o]))
                                      + " that this object draws; the kit only replaces carried class chars"})

    pal_c, pal_t = palette(C, pid), palette(T, pid)
    pal_o = palette(O, pid) if O else pal_t
    idx = []
    for i in range(PAL_WORDS):
        if pal_c[i] == pal_t[i]:
            continue
        st = status(pal_c[i], pal_t[i], pal_o[i])
        if st == "edit":
            idx.append(i)
        else:
            blocked.append({"item": f"palette word {i}", "reason": f"{st}: base changed it after the candidate"})
    splices = []
    for i in idx:
        if splices and splices[-1]["first"] + len(splices[-1]["words"]) == i:
            splices[-1]["words"].append(f"${pal_c[i]:04X}")
        else:
            splices.append({"first": i, "words": [f"${pal_c[i]:04X}"]})

    txt = KITS_DIR / f"{a.kit}.slot3.txt"
    KITS_DIR.mkdir(exist_ok=True)
    txt.write_text(sheet_codec.grid_to_text(grid))
    words_path = DATA_DIR / f"{a.profile}.words.json"
    kit_note = f"kit {a.kit}: classes the candidate edited that fit the private row"
    carried = {f"{o:03X}": [f"${v:04X}" for v in edit[o]] for o in AUTHORED_CLASSES if o in included}
    old = json.loads(words_path.read_text()) if words_path.exists() else None
    if old is not None and old.get("note") != kit_note:
        # A profile authored elsewhere (extract): keep its header and every class the
        # kit does not carry; only the carried classes take the candidate's words.
        changed = sorted(c for c, v in carried.items() if old["classes"].get(c) not in (None, v))
        merged = dict(old["classes"], **carried)
        old["classes"] = {f"{o:03X}": merged[f"{o:03X}"] for o in AUTHORED_CLASSES if f"{o:03X}" in merged}
        words_doc = old
        print(f"{words_path.relative_to(REPO)}: kept {len(merged) - len(carried)} uncarried classes; "
              f"{len(changed)} carried classes changed words" + (": " + " ".join(changed) if changed else ""))
    else:
        words_doc = {
            "profile": a.profile,
            "source_rom_sha256": hashlib.sha256(C).hexdigest(),
            "base_rom_sha256": hashlib.sha256(T).hexdigest(),
            "reference_rom_sha256": None,
            "note": kit_note,
            "classes": carried,
        }
    words_path.write_text(json.dumps(words_doc, indent=1) + "\n")
    kit = {
        "kit": a.kit,
        "inventory_id": a.inventory_id,
        "verdict": "partial" if blocked else "routed",
        "profile": a.profile,
        "source_rom_sha256": hashlib.sha256(C).hexdigest(),
        "origin_rom_sha256": hashlib.sha256(O).hexdigest() if O else None,
        "base_rom_sha256": hashlib.sha256(T).hexdigest(),
        "rooms": [f"{r:03X}" for r in rooms],
        "base_blockset": f"0x{bs:02X}",
        "base_palette": f"0x{pid:02X}",
        "private_row": f"0x{a.row:02X}",
        "sheets": [{"slot": 3, "sheet": f"0x{a.sheet:02X}", "copy_of": f"0x{slots[3]:02X}",
                    "source": txt.name, "decoded_sha256": hashlib.sha256(raw).hexdigest()}],
        "char_map": {f"{c:03X}": f"{n:03X}" for c, n in sorted(char_map.items())},
        "in_place": [f"{c:03X}" for c in sorted(in_place)],
        "tile_types": {f"{n:03X}": f"0x{t:02X}" for n, t in sorted(types.items())},
        "palette": ({"id": f"0x{a.palette:02X}", "copy_of": f"0x{pid:02X}",
                     "copy_offset": f"0x{rom_word(T, snes_pc(PAL_INDEX) + pid):04X}",
                     "splices": splices} if splices else None),
        "classes": [f"{o:03X}" for o in AUTHORED_CLASSES if o in included],
        "blocked": blocked,
        "free_slot3_left": len(free),
        "note": a.note or "",
    }
    out = KITS_DIR / f"{a.kit}.kit.json"
    out.write_text(json.dumps(kit, indent=1) + "\n")
    print(f"{out.relative_to(REPO)}: {len(included)}/{len(edit)} edited classes, "
          f"{len(char_map)} relocated + {len(in_place)} in place, {len(free)} free left, "
          f"{len(types)} tile types, {sum(len(s['words']) for s in splices)} palette words, "
          f"{len(blocked)} blocked")
    for b in blocked:
        print(f"  blocked {b['item']}: {b['reason']}")
    hit = sorted((set(char_map.values()) | in_place) & floors)
    if hit:
        print(f"  warning: kit art replaces floor-fill chars {' '.join(f'{c:03X}' for c in hit)}; "
              f"rooms whose floor uses them draw kit art (--protect-floors keeps them)")
    return 0


# ------------------------------------------------------------------- build
def runtime_oosg_remaps(kit: dict) -> list[dict]:
    """Source-only identity bindings do not need a second runtime dispatch."""
    return [r for r in kit.get("oosg_remaps", []) if not r.get("preview_only", False)]


def validate_preview_binding(kit: dict, entry: dict) -> None:
    """Prove a preview binding names the ordinary dungeon OOSG source."""
    import sheet_codec

    label = f"{kit['kit']}: preview_only"
    if type(entry.get("preview_only", False)) is not bool:
        raise SystemExit(f"{label} must be a boolean")
    if not entry.get("preview_only", False):
        return
    sid = hx(entry.get("oosg_sheet"))
    if hx(entry.get("remap_from")) != sid or entry.get("world") != 3:
        raise SystemExit(f"{label} requires an identity binding in dungeon world 3")
    rooms = {hx(r) for r in kit.get("rooms", [])}
    if not rooms:
        raise SystemExit(f"{label} requires declared rooms")
    config = json.loads(CONFIG.read_text())
    bound_rooms = {hx(r) for g in config["groups"] if g["profile"] == kit["profile"]
                   for r in g["rooms"]}
    if rooms != bound_rooms:
        raise SystemExit(f"{label} declared rooms differ from the profile bindings")
    spec = json.loads((REPO / "Data/graphics/source_sprite_sheets.json").read_text())
    if any(hx(w.get("room")) in rooms and w.get("world") != 3
           for w in spec.get("window_worlds", []) if "room" in w):
        raise SystemExit(f"{label} conflicts with a room world override")
    candidates = [s for s in spec["sheets"]
                  if hx(s.get("global_sheet")) == sid and 3 in s.get("worlds", [])]
    source = entry.get("source")
    if len(candidates) != 1 or not isinstance(source, str):
        raise SystemExit(f"{label} needs one registered world-3 source")
    registered = candidates[0]
    source_path = (REPO / source).resolve()
    expected_path = (REPO / "Data/graphics" / registered["source"]).resolve()
    if (not source_path.is_relative_to(REPO.resolve()) or source_path != expected_path
            or entry.get("decoded_sha256") != registered.get("decoded_sha256")):
        raise SystemExit(f"{label} source/hash differs from the OOSG registry")
    raw = bytes(sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(source_path.read_text())))
    if len(raw) != 1536 or hashlib.sha256(raw).hexdigest() != entry["decoded_sha256"]:
        raise SystemExit(f"{label} decoded source hash mismatch (expected packed 3bpp)")
    entry["_preview_flag"] = registered.get("flag")


def load_kits() -> list[dict]:
    """Every registered kit, validated; routed kits sorted by private row."""
    kits = []
    sheets_seen: dict[int, str] = {}
    pal_seen: dict[int, str] = {}
    room_sheets_seen: set[tuple[int, int]] = set()
    for f in sorted(KITS_DIR.glob("*.kit.json")):
        k = json.loads(f.read_text())
        name = f.name[: -len(".kit.json")]
        if k.get("kit") != name:
            raise SystemExit(f"{f.name}: kit name must match the file name")
        if k.get("verdict") not in VERDICTS:
            raise SystemExit(f"{f.name}: verdict must be one of {VERDICTS}")
        row = hx(k.get("private_row"))
        shared_row_kit = k.get("share_row_kit")
        pal = k.get("palette")
        epal = k.get("expanded_palette")
        sheets = k.get("sheets") or []
        oosg_remaps = k.get("oosg_remaps") or []
        sync_streams = k.get("sync_streams") or []
        door_frames = k.get("door_frames")
        sync_st = hx(k.get("sync_style"))
        cmap = {int(c, 16): int(n, 16) for c, n in (k.get("char_map") or {}).items()}
        types = {int(c, 16): hx(t) for c, t in (k.get("tile_types") or {}).items()}
        floor_in_place = [hx(c) for c in (k.get("floor_in_place") or [])]
        if shared_row_kit is not None and (row is not None or sheets or cmap or types or floor_in_place):
            raise SystemExit(f"{f.name}: share_row_kit cannot also specify private_row, sheets, char_map, tile_types or floor_in_place")
        if (cmap or floor_in_place) and row is None:
            raise SystemExit(f"{f.name}: char_map and floor_in_place need a private_row")
        if sheets and row is None:
            if sync_st is None or any(s.get("sheet") is not None or hx(s.get("remap_from")) is None for s in sheets):
                raise SystemExit(f"{f.name}: sheets without a private_row require sync_style and remap_from")
            if any(s.get("high_palette_chars") for s in sheets):
                raise SystemExit(f"{f.name}: high_palette_chars requires a private_row")
        if types and row is None and sync_st is None:
            raise SystemExit(f"{f.name}: tile_types need a private_row or sync_style")
        if oosg_remaps and sync_st is None:
            raise SystemExit(f"{f.name}: oosg_remaps require sync_style")
        for om in oosg_remaps:
            validate_preview_binding(k, om)
            om_slot = int(om["slot"])
            om_rf = hx(om["remap_from"])
            om_sid = hx(om["oosg_sheet"])
            om_world = int(om.get("world", 3))
            if om_slot not in (0, 1, 2, 3, 4, 5, 6, 7) or om_rf is None or om_sid is None:
                raise SystemExit(f"{f.name}: invalid oosg_remaps entry {om}")
            if not (0xDF <= om_sid <= 0xFE) or not (0 <= om_world < 4):
                raise SystemExit(f"{f.name}: oosg_remaps sheet must be $DF-$FE and world 0..3")
        if not isinstance(sync_streams, list):
            raise SystemExit(f"{f.name}: sync_streams must be a list")
        if sync_streams and sync_st is None:
            raise SystemExit(f"{f.name}: sync_streams require sync_style")
        seen_stream_rf: set[int] = set()
        for ss in sync_streams:
            if not isinstance(ss, dict):
                raise SystemExit(f"{f.name}: invalid sync_streams entry {ss}")
            ss_rf = hx(ss.get("remap_from"))
            if ss_rf is None or not 0 <= ss_rf <= 0xFF:
                raise SystemExit(f"{f.name}: sync_streams remap_from must be $00-$FF")
            if ss_rf in seen_stream_rf:
                raise SystemExit(f"{f.name}: duplicate sync_streams remap_from ${ss_rf:02X}")
            seen_stream_rf.add(ss_rf)
            sym = ss.get("symbol")
            sf = ss.get("stream_file")
            if not sym and not sf:
                raise SystemExit(f"{f.name}: sync_streams entry ${ss_rf:02X} needs symbol or stream_file")
            if sym is not None and (not isinstance(sym, str) or not sym.strip()):
                raise SystemExit(f"{f.name}: sync_streams entry ${ss_rf:02X} has invalid symbol")
            # dungeon-render resolves WallSel_KitRemap_* via kit sheet sources, but
            # Oracle_* / other external symbols need stream_file or bind fails with
            # "No graphics source bound for stream …".
            if isinstance(sym, str) and sym.strip():
                remap_ok = sym.startswith("WallSel_KitRemap_") or sym.startswith(
                    "WallSel_SyncStream_"
                )
                if not remap_ok and not sf:
                    raise SystemExit(
                        f"{f.name}: sync_streams ${ss_rf:02X} symbol {sym} "
                        f"needs stream_file for dungeon-render bind"
                    )
            if sf is not None:
                sf_path = REPO / str(sf)
                if not sf_path.is_file():
                    raise SystemExit(f"{f.name}: sync_streams stream_file missing: {sf}")
                if not sym and sf_path.suffix != ".lz2":
                    raise SystemExit(f"{f.name}: inline sync_streams stream_file without symbol must be .lz2: {sf}")
        if door_frames is not None:
            if not isinstance(door_frames, dict) or sync_st is None:
                raise SystemExit(f"{f.name}: door_frames must be an object and requires sync_style")
            pl = door_frames.get("pattern_lookup")
            if not isinstance(pl, str) or not pl.strip():
                raise SystemExit(f"{f.name}: door_frames requires pattern_lookup symbol")
            for ptr_key in ("grand_exit_s", "stair_up_n", "stair_down_n"):
                pv = door_frames.get(ptr_key)
                if pv is not None and (not isinstance(pv, str) or not pv.strip()):
                    raise SystemExit(f"{f.name}: door_frames {ptr_key} must be null or symbol string")
            df_json = door_frames.get("json")
            if df_json is not None and not (REPO / str(df_json)).is_file():
                raise SystemExit(f"{f.name}: door_frames json missing: {df_json}")
            height = door_frames.get("grand_exit_height", 6)
            if height not in (6, 8):
                raise SystemExit(f"{f.name}: grand_exit_height must be 6 or 8 tile rows")
            if height == 8:
                if not df_json or not door_frames.get("grand_exit_s"):
                    raise SystemExit(f"{f.name}: an eight-row exit needs a pattern and frame JSON")
                frames = json.loads((REPO / df_json).read_text())
                face = frames.get("south_fancy_exit", {})
                stamp = frames.get("stamps", {}).get(face.get("stamp"), {})
                if (face.get("origin") != [-3, -4] or face.get("size") != [10, 8]
                        or stamp.get("height") != 8 or stamp.get("width") != 10
                        or len(stamp.get("words", [])) != 80):
                    raise SystemExit(f"{f.name}: eight-row exit must have 80 words at [-3,-4]")
        if row is not None and row not in PRIVATE_ROWS:
            raise SystemExit(f"{f.name}: private_row must be one of "
                             + ", ".join(f"${r:02X}" for r in PRIVATE_ROWS))
        if (row is not None or shared_row_kit is not None or pal or epal or oosg_remaps or sync_streams or door_frames) and not k.get("profile"):
            raise SystemExit(f"{f.name}: a kit with a private row, shared row, palette, oosg_remaps, sync_streams or door_frames needs a profile")
        if (row is not None or shared_row_kit is not None or pal or epal or oosg_remaps or sync_streams or door_frames) and k["verdict"] not in ("routed", "partial"):
            raise SystemExit(f"{f.name}: only routed/partial kits may claim a row, palette, oosg_remaps, sync_streams or door_frames")
        room_sheets = k.get("room_sheets") or []
        if room_sheets:
            if k["verdict"] != "routed" or hx(k.get("base_blockset")) is None or hx(k.get("stream_bank")) is None:
                raise SystemExit(f"{f.name}: room_sheets need verdict routed, base_blockset and stream_bank")
            seen_rs = set()
            for rs in room_sheets:
                rr, rf, slot = hx(rs.get("room")), hx(rs.get("remap_from")), int(rs.get("slot", -1))
                if rr is None or not 0 <= rr < ROOM_COUNT or rf is None or not 3 <= slot <= 6:
                    raise SystemExit(f"{f.name}: invalid room_sheets entry {rs}")
                if hx(rs.get("copy_of")) != rf or not rs.get("source") or not rs.get("decoded_sha256"):
                    raise SystemExit(f"{f.name}: room_sheets entry needs copy_of == remap_from, source and decoded_sha256")
                if any(not 0 <= int(i) < 64 for i in rs.get("keep_tiles", [])):
                    raise SystemExit(f"{f.name}: room_sheets keep_tiles must be 0..63")
                if (rr, rf) in seen_rs or (rr, rf) in room_sheets_seen:
                    raise SystemExit(f"{f.name}: room ${rr:03X} sheet ${rf:02X} already has a room sheet")
                seen_rs.add((rr, rf))
            room_sheets_seen |= seen_rs
        slots_seen = set()
        for s in sheets:
            sid, rf, slot = hx(s.get("sheet")), hx(s.get("remap_from")), int(s["slot"])
            if sid is not None:
                if sid not in KIT_SHEETS:
                    raise SystemExit(f"{f.name}: sheet ${sid:02X} is not an available wall-kit row ($F3-$FE excluding Sky $F5)")
                if sid in sheets_seen:
                    raise SystemExit(f"{f.name}: sheet ${sid:02X} is also used by {sheets_seen[sid]}")
                if not 3 <= slot <= 6 or slot in slots_seen:
                    raise SystemExit(f"{f.name}: sheet slot must be a unique 3-6")
                sheets_seen[sid] = name
            else:
                if rf is None:
                    raise SystemExit(f"{f.name}: sheet slot {slot} needs either sheet or remap_from")
                if slot not in (0, 1, 2, 3, 5, 6) or slot in slots_seen:
                    raise SystemExit(f"{f.name}: remap_from sheet slot must be a unique 0-3 or 5-6")
            slots_seen.add(slot)
            high = [hx(c) for c in s.get("high_palette_chars", [])]
            if high and (slot != 6 or any(c < 0x180 or c >= 0x1B0 for c in high)):
                raise SystemExit(f"{f.name}: high_palette_chars only supports static slot-6 chars $180-$1AF")
            if len(set(high)) != len(high) or any(c not in cmap.values() or c not in types for c in high):
                raise SystemExit(f"{f.name}: high_palette_chars needs unique mapped chars with tile types")
        sync_st = hx(k.get("sync_style"))
        if sync_st is not None and not 0x80 <= sync_st <= 0xFF:
            raise SystemExit(f"{f.name}: sync_style must be $80-$FF (Light-World sheet-only sync)")
        sb = hx(k.get("stream_bank"))
        if sb is not None and sb not in STREAM_BANK_RANGES:
            raise SystemExit(f"{f.name}: unsupported stream_bank ${sb:02X}")
        if sb in SYNC_ONLY_STREAM_BANKS and sync_st is None:
            raise SystemExit(f"{f.name}: stream_bank ${sb:02X} requires sync_style")
        # A compressed sheet may occupy a different reserved slice than the kit default.
        slice_pins = [k.get("stream_slice"), *(sheet.get("stream_slice") for sheet in k.get("sheets", []))]
        for raw_slice in (pin for pin in slice_pins if pin is not None):
            if isinstance(raw_slice, bool) or not isinstance(raw_slice, int):
                raise SystemExit(f"{f.name}: stream_slice must be an integer")
            eff_bank = sb if sb is not None else 0x45
            slices = STREAM_BANK_RANGES[eff_bank]
            if not 0 <= raw_slice < len(slices):
                raise SystemExit(
                    f"{f.name}: stream_slice {raw_slice} out of range for bank ${eff_bank:02X} "
                    f"(0..{len(slices) - 1})"
                )
        for c, n in cmap.items():
            if c >= 0x200 or (n >> 6) not in slots_seen:
                raise SystemExit(f"{f.name}: char {c:03X} -> {n:03X} needs a kit sheet in slot {n >> 6}")
        for c in floor_in_place:
            if c is None or c >= 0x200 or (c >> 6) not in slots_seen or 0x1B0 <= c < 0x1D0:
                raise SystemExit(f"{f.name}: invalid floor_in_place char {c!r}")
        if len(set(cmap.values())) != len(cmap):
            raise SystemExit(f"{f.name}: two chars map to one target")
        for n, t in types.items():
            if not 0 <= n < 0x200 or not 0 <= t <= 0xFF:
                raise SystemExit(f"{f.name}: bad tile type {n:03X}={t}")
        if pal:
            pid = hx(pal["id"])
            if pid not in PRIVATE_PALETTES or pid in pal_seen:
                raise SystemExit(f"{f.name}: palette ${pid:02X} is not a free private palette id")
            pal_seen[pid] = name
            used = set()
            for sp in pal["splices"]:
                rng = set(range(sp["first"], sp["first"] + len(sp["words"])))
                if used & rng or max(rng) >= PAL_WORDS:
                    raise SystemExit(f"{f.name}: palette splices overlap or exceed {PAL_WORDS} words")
                used |= rng
        if epal:
            if pal:
                raise SystemExit(f"{f.name}: cannot specify both palette and expanded_palette")
            if hx(k.get("sync_style")) is None:
                raise SystemExit(f"{f.name}: expanded_palette requires sync_style")
            used = set()
            for sp in epal["splices"]:
                rng = set(range(sp["first"], sp["first"] + len(sp["words"])))
                if used & rng or max(rng) >= PAL_WORDS:
                    raise SystemExit(f"{f.name}: expanded_palette splices overlap or exceed {PAL_WORDS} words")
                used |= rng
        if k.get("expanded_palette_bank") is not None:
            # Opt-in: place this kit's 180 B palette after its stream bank's streams instead of the
            # full Bank $62 WSR3 block (WallSel_ExpandedPalTable stores a dl, so any bank works).
            epb = hx(k["expanded_palette_bank"])
            if not epal:
                raise SystemExit(f"{f.name}: expanded_palette_bank requires expanded_palette")
            if epb == 0x62 or len(STREAM_BANK_RANGES.get(epb, ())) != 1:
                raise SystemExit(f"{f.name}: expanded_palette_bank ${epb:02X} must be a single-range stream bank other than $62")
        k["_row"], k["_cmap"], k["_types"], k["_shared_kit"] = row, cmap, types, None
        kits.append(k)
    by_kit = {k["kit"]: k for k in kits}
    for k in kits:
        palette_owner = k.get("share_palette_kit")
        if palette_owner is not None:
            owner = by_kit.get(palette_owner)
            if k.get("palette") or not owner or not owner.get("palette"):
                raise SystemExit(f"{k['kit']}: share_palette_kit needs a distinct physical palette owner")
            k["_inherited_palette"] = owner["palette"]
        sr = k.get("share_row_kit")
        if sr is not None:
            src = by_kit.get(sr)
            if src is None or src["_row"] is None:
                raise SystemExit(f"{k['kit']}: share_row_kit {sr!r} must name a kit with a private_row")
            k["_shared_kit"] = src
    routed = sorted((k for k in kits if k["_row"] is not None), key=lambda k: k["_row"])
    rows = [k["_row"] for k in routed]
    if rows != list(range(KIT_ROW0, KIT_ROW0 + len(rows))):
        raise SystemExit(f"kit rows must be contiguous from ${KIT_ROW0:02X}, got {rows}")
    for i, k in enumerate(routed):
        k["_index"] = i
    return kits


def load_config() -> tuple[list[dict], list[dict], list[int], dict[int, str]]:
    cfg = json.loads(CONFIG.read_text())
    profiles = sorted(cfg["profiles"], key=lambda p: p["id"])
    ids = [p["id"] for p in profiles]
    if ids != list(range(1, len(ids) + 1)):
        raise SystemExit(f"profile ids must be 1..N with no gaps, got {ids}")
    by_name = {p["name"]: p for p in profiles}
    room_profile = [0] * ROOM_COUNT
    # A room may be in one Light World group and one world='abyss' group (shared
    # Kalyxo/Abyss rooms); in the Eon Abyss the abyss binding wins (wall_profile_selector.asm).
    owner: dict[int, str] = {}
    abyss_owner: dict[int, str] = {}
    for g in cfg["groups"]:
        if g["profile"] not in by_name:
            raise SystemExit(f"group {g['name']}: unknown profile {g['profile']}")
        world = g.get("world")
        if world not in (None, "abyss"):
            raise SystemExit(f"group {g['name']}: unsupported world {world!r} (expected omitted or 'abyss')")
        pid = by_name[g["profile"]]["id"]
        seen = abyss_owner if world == "abyss" else owner
        for r in (int(x, 16) for x in g["rooms"]):
            if not 0 <= r < ROOM_COUNT:
                raise SystemExit(f"group {g['name']}: room {r:03X} out of range")
            if r in seen:
                raise SystemExit(f"room {r:03X} is in both {seen[r]} and {g['name']}")
            seen[r] = g["name"]
            if world is None:
                room_profile[r] = pid
    for r, name in abyss_owner.items():
        owner.setdefault(r, name)
    return profiles, cfg["groups"], room_profile, owner


def load_abyss_only_rooms(profiles: list[dict], groups: list[dict]) -> list[tuple[int, int]]:
    """Sorted (room_id, profile_id) pairs for groups gated on Eon Abyss ($7EF3CA == $40)."""
    by_name = {p["name"]: p["id"] for p in profiles}
    pairs: list[tuple[int, int]] = []
    for g in groups:
        if g.get("world") != "abyss":
            continue
        pid = by_name[g["profile"]]
        for r in (int(x, 16) for x in g["rooms"]):
            pairs.append((r, pid))
    return sorted(pairs)


def bind_kits(profiles: list[dict], kits: list[dict]) -> dict[str, dict]:
    """profile name -> kit; every kit with a route must be bound to its profile."""
    by_kit = {k["kit"]: k for k in kits}
    bound: dict[str, dict] = {}
    for p in profiles:
        if not p.get("kit"):
            continue
        k = by_kit.get(p["kit"])
        if k is None:
            raise SystemExit(f"profile {p['name']}: unknown kit {p['kit']}")
        if k.get("profile") != p["name"]:
            raise SystemExit(f"kit {k['kit']} names profile {k.get('profile')}, not {p['name']}")
        if any(b is k for b in bound.values()):
            raise SystemExit(f"kit {k['kit']} is bound to two profiles")
        bound[p["name"]] = k
    for k in kits:
        if (k["_row"] is not None or k.get("share_row_kit") or k.get("palette") or k.get("expanded_palette") or k.get("oosg_remaps") or k.get("sheets") or k.get("sync_streams") or k.get("door_frames")) and k.get("profile") not in bound:
            raise SystemExit(f"kit {k['kit']} has a route but no profile binds it")
    return bound


def render() -> str:
    profiles, groups, room_profile, _ = load_config()
    abyss_rooms = load_abyss_only_rooms(profiles, groups)
    kits = load_kits()
    bound = bind_kits(profiles, kits)
    for g in groups:
        if g.get("world") == "abyss" and g["profile"] in bound:
            raise SystemExit(f"group {g['name']}: world='abyss' groups must use a words-only profile (no kit)")
    routed = sorted((k for k in kits if k["_row"] is not None), key=lambda k: k["_row"])
    words_by_profile = []
    for p in profiles:
        doc = json.loads((DATA_DIR / p["words"]).read_text())
        cls = {int(k, 16): [int(v.lstrip("$"), 16) for v in vals]
               for k, vals in doc["classes"].items()}
        for o, vals in cls.items():
            if o not in AUTHORED_CLASSES:
                raise SystemExit(f"{p['words']}: object {o:03X} is not an authored selector class")
            if len(vals) != span_words(o):
                raise SystemExit(f"{p['words']}: object {o:03X} needs {span_words(o)} words")
        diag_mode = p.get("diag_both", True)  # False: opt-out; "face": kit-drawn wall face
        if diag_mode not in (True, False, "face"):
            raise SystemExit(f"profile {p['name']}: diag_both must be true, false or \"face\"")
        if diag_mode == "face":
            pal = p.get("diag_both_pal")
            pals = pal if isinstance(pal, list) else [pal]
            if len(pals) not in (1, 5) or not all(isinstance(v, int) and 0 <= v <= 7 for v in pals):
                raise SystemExit(f"profile {p['name']}: diag_both \"face\" needs diag_both_pal 0-7 (or 5 of them)")
            for o in DIAG_BOTH:
                cls[o] = diag_both_face(o, pal)
        elif diag_mode:  # profile opt-out when its top-diagonal words do not suit $015-$020
            for o, top in DIAG_BOTH_FROM.items():
                if top in cls:
                    cls[o] = list(cls[top])
        caps = p.get("column_caps")
        if caps not in (None, "blank"):
            raise SystemExit(f"profile {p['name']}: column_caps must be \"blank\" or unset")
        if caps == "blank":
            for o, (vals, outer) in WALL_COLUMNS_VANILLA.items():
                cls[o] = [CEILING_WORD if i in outer else w for i, w in enumerate(vals)]
        kit = bound.get(p["name"])
        eff_cmap = kit["_cmap"] if kit and kit["_cmap"] else (
            kit["_shared_kit"]["_cmap"] if kit and kit.get("_shared_kit") else {}
        )
        if eff_cmap:
            cls = {o: [(w & ~0x3FF) | eff_cmap.get(w & 0x3FF, w & 0x3FF) for w in vals]
                   for o, vals in cls.items()}
        if kit:
            collision_kit = kit.get("_shared_kit") or kit
            for obj in CARPET_TRIM:
                for word in cls.get(obj, ()):
                    char = word & 0x3FF
                    # $173 is the native carpet edge; remapped glyphs need an explicit floor type.
                    attr = collision_kit["_types"].get(char, 0 if char == 0x173 else None)
                    if attr != 0:
                        raise SystemExit(
                            f"{p['name']}: carpet trim object ${obj:03X} uses CHR ${char:03X} "
                            f"with tile type {attr!r}; carpet edges must be walkable ($00)"
                        )
        words_by_profile.append((p, doc, cls, kit))

    out: list[str] = []
    E = out.append
    E("; GENERATED by Scripts/Generate/gen_wall_profiles.py build - do not edit by hand.")
    E("; Input: Dungeons/Data/wall_profiles/wall_profiles.json + *.words.json,")
    E(";        Dungeons/Data/kits/*.kit.json")
    for p, doc, cls, kit in words_by_profile:
        E(f"; profile {p['id']} {p['name']}: {len(cls)} classes, "
          f"source ROM {doc['source_rom_sha256'][:8]}, base {doc['base_rom_sha256'][:8]}"
          + (f", kit {kit['kit']}" if kit else ""))
    for g in groups:
        E(f"; group {g['name']} -> {g['profile']}: {' '.join(g['rooms'])}")
    E(f"!WALLSEL_CLASS_COUNT = {len(CLASSES)}")
    E(f"!WALLSEL_PROFILE_COUNT = {len(profiles)}")
    E("")
    E("; class index per subtype-1 object ($FF = vanilla). Indexed by obj.")
    s1 = [0xFF] * 0xF8
    s2 = [0xFF] * 0x40
    for ci, o in enumerate(CLASSES):
        if o < 0x100:
            s1[o] = ci
        else:
            s2[o - 0x100] = ci
    E("WallSel_Sub1Class:")
    for i in range(0, len(s1), 16):
        E("  db " + ", ".join(f"${v:02X}" for v in s1[i:i + 16]))
    E("WallSel_Sub2Class:  ; indexed by obj-$100")
    for i in range(0, len(s2), 16):
        E("  db " + ", ".join(f"${v:02X}" for v in s2[i:i + 16]))
    E("; profile per room ID ($A0), 0 = none")
    E("WallSel_RoomProfile:")
    for i in range(0, ROOM_COUNT, 16):
        E("  db " + ", ".join(f"${v:02X}" for v in room_profile[i:i + 16]))
    E("; Abyss ($7EF3CA == $40) shared-room bindings: (dw room, db profile), $FFFF end.")
    E("; Checked before WallSel_RoomProfile in the Abyss; a shared room's LW kit (if any) stays LW-only.")
    E(f"!WALLSEL_ABYSS_SHARED_COUNT = {len(abyss_rooms)}")
    E("WallSel_AbyssOnlyRooms:")
    for r, pid in abyss_rooms:
        E(f"  dw ${r:04X} : db ${pid:02X}")
    E("  dw $FFFF")
    E("WallSel_ProfileBase:  ; (profile-1)*CLASS_COUNT*2")
    E("  dw " + ", ".join(f"${i * len(CLASSES) * 2:04X}" for i in range(len(profiles))))
    data: list[int] = []
    src: list[int] = []
    ln: list[int] = []
    # Deduplicate + pack unique spans with contiguous sub-span & suffix/prefix overlap reuse
    # (deterministic; every slot still points to its exact contiguous word slice in WallSel_Data).
    unique_spans: list[tuple[int, ...]] = []
    seen_keys: set[tuple[int, ...]] = set()
    for _p, _doc, cls, _k in words_by_profile:
        for o in CLASSES:
            if o in cls:
                key = tuple(cls[o])
                if key not in seen_keys:
                    seen_keys.add(key)
                    unique_spans.append(key)
    # 1) Remove any span that is already a contiguous sub-span of a longer span.
    ordered = sorted(unique_spans, key=len, reverse=True)
    kept: list[tuple[int, ...]] = []
    sub_of: dict[tuple[int, ...], tuple[tuple[int, ...], int]] = {}
    for sp in ordered:
        n = len(sp)
        found = None
        for parent in kept:
            if len(parent) >= n:
                for i in range(len(parent) - n + 1):
                    if parent[i] == sp[0] and parent[i:i + n] == sp:
                        found = (parent, i)
                        break
                if found is not None:
                    break
        if found is not None:
            sub_of[sp] = found
        else:
            kept.append(sp)
    # 2) Greedily append remaining spans choosing maximum suffix-prefix overlap with tail of `data`.
    span_start_word: dict[tuple[int, ...], int] = {}
    remaining = list(kept)
    while remaining:
        if not data:
            sp = remaining.pop(0)
            span_start_word[sp] = 0
            data.extend(sp)
            continue
        best_idx, best_ov = 0, 0
        for idx, sp in enumerate(remaining):
            max_ov = min(len(sp) - 1, len(data))
            for ov in range(max_ov, best_ov, -1):
                if data[-ov:] == list(sp[:ov]):
                    best_idx, best_ov = idx, ov
                    break
        sp = remaining.pop(best_idx)
        span_start_word[sp] = len(data) - best_ov
        data.extend(sp[best_ov:])
    for sp, (parent, off) in sub_of.items():
        span_start_word[sp] = span_start_word[parent] + off
    for _p, _doc, cls, _k in words_by_profile:
        for o in CLASSES:
            if o in cls:
                key = tuple(cls[o])
                start = span_start_word[key] * 2
                span_src = start + 2 * (len(key) - 1)
                span_len = 2 * (len(key) - 1)
                src.append(span_src)
                ln.append(span_len)
            else:
                src.append(0xFFFF)
                ln.append(0xFFFF)
    if len(data) * 2 > WALLSEL_DATA_END - WALLSEL_DATA_ORG:
        raise SystemExit(f"WallSel data exceeds the ${WALLSEL_DATA_ORG:06X}-${WALLSEL_DATA_END - 1:06X} allocation")
    if (len(src) + len(ln)) * 2 > (SLOT_TABLE_END - SLOT_TABLE_ORG):
        raise SystemExit(
            f"WallSel_SlotSrc+WallSel_SlotLen ({(len(src) + len(ln)) * 2} B) exceeds "
            f"${SLOT_TABLE_ORG:06X}-${SLOT_TABLE_END - 1:06X} "
            f"({SLOT_TABLE_END - SLOT_TABLE_ORG} B)"
        )
    E("")
    E(
        f"; Place WallSel_SlotSrc/SlotLen in Bank $68 "
        f"(${SLOT_TABLE_ORG:06X}-${SLOT_TABLE_END - 1:06X}, "
        f"{SLOT_TABLE_END - SLOT_TABLE_ORG:,} B) so $44E000-$44FFFF stays small as profiles scale."
    )
    E("pushpc")
    E(f"org ${SLOT_TABLE_ORG:06X}")
    E("WallSel_SlotSrc:  ; byte offset of LAST word in WallSel_Data, $FFFF = vanilla")
    for i in range(0, len(src), 10):
        E("  dw " + ", ".join(f"${v:04X}" for v in src[i:i + 10]))
    E("WallSel_SlotLen:  ; span bytes - 2")
    for i in range(0, len(ln), 10):
        E("  dw " + ", ".join(f"${v:04X}" for v in ln[i:i + 10]))
    E("WallSel_SlotTables_End:")
    E(
        f"assert pc() <= ${SLOT_TABLE_END:06X}, "
        f"\"WallSel_SlotSrc/SlotLen exceeded ${SLOT_TABLE_ORG:06X}-${SLOT_TABLE_END - 1:06X}\""
    )
    E("pullpc")
    E("")
    E(f"; Place WallSel_Data in Bank $63 (${WALLSEL_DATA_ORG:06X}-${WALLSEL_DATA_END - 1:06X}) so $44E000-$44FFFF keeps headroom and Bank $55 stays free for Yaze PageTile16 spill.")
    E("pushpc")
    E(f"org ${WALLSEL_DATA_ORG:06X}")
    E(f"WallSel_Data:  ; {len(data)} words")
    for i in range(0, len(data), 8):
        E("  dw " + ", ".join(f"${v:04X}" for v in data[i:i + 8]))
    E("WallSel_Data_End:")
    E(f"assert pc() <= ${WALLSEL_DATA_END:06X}, \"WallSel_Data exceeded ${WALLSEL_DATA_ORG:06X}-${WALLSEL_DATA_END - 1:06X}\"")
    E("pullpc")
    E("")
    E("; ---- kit graphics routes (Dungeons/Data/kits/kits.asm writes the rows,")
    E("; palettes and sheets; Dungeons/wall_profile_selector.asm swaps them in)")
    for k in kits:
        route = []
        if k["_row"] is not None:
            route.append(f"row ${k['_row']:02X} (kit {k['_index']})")
        elif k.get("_shared_kit") is not None:
            sk = k["_shared_kit"]
            route.append(f"row ${sk['_row']:02X} (shared from {sk['kit']})")
        if k.get("palette"):
            route.append(f"palette ${hx(k['palette']['id']):02X}")
        elif k.get("expanded_palette"):
            route.append(f"expanded_palette (sync ${hx(k['sync_style']):02X})")
        elif k.get("sync_streams"):
            route.append(f"sync_streams (sync ${hx(k['sync_style']):02X})")
        if k.get("door_frames"):
            route.append("door_frames")
        for rs in k.get("room_sheets") or []:
            route.append(f"room ${hx(rs['room']):03X} slot {rs['slot']} sheet ${hx(rs['remap_from']):02X} (kits.asm)")
        E(f"; kit {k['kit']} [{k['verdict']}] profile {k.get('profile') or '-'}: "
          + (", ".join(route) if route else "no route"))
    has_route = any(k["_row"] is not None or k.get("palette") or k.get("share_row_kit") or k.get("expanded_palette") or k.get("sheets") or k.get("oosg_remaps") or k.get("sync_streams") or k.get("door_frames") for k in kits)
    E(f"!WALLSEL_GFX = {1 if has_route else 0}")
    E(f"!WALLSEL_KIT_ROW0 = ${KIT_ROW0:02X}")
    E(f"!WALLSEL_KIT_COUNT = {len(routed)}")
    bs = [0xFF] * len(profiles)
    pl = [0xFF] * len(profiles)
    for p, _doc, _cls, k in words_by_profile:
        row_eff = k["_row"] if k and k["_row"] is not None else (
            k["_shared_kit"]["_row"] if k and k.get("_shared_kit") is not None else None
        )
        if row_eff is not None:
            bs[p["id"] - 1] = row_eff
        if k and (pal := k.get("palette") or k.get("_inherited_palette")):
            pl[p["id"] - 1] = hx(pal["id"])
    E("WallSel_ProfileBlockset:  ; private row per profile-1, $FF = keep the header blockset")
    E("  db " + ", ".join(f"${v:02X}" for v in bs))
    E("WallSel_ProfilePalette:  ; BG palette id*2 for $0AB6 per profile-1, $FF = keep")
    E("  db " + ", ".join(f"${v:02X}" for v in pl))
    ss = [0] * len(profiles)
    for p, _doc, _cls, k in words_by_profile:
        if k and k.get("sync_style") is not None:
            ss[p["id"] - 1] = hx(k["sync_style"])
    E("WallSel_ProfileSyncStyle:  ; sync style id per profile-1, $00 = none")
    E("  db " + ", ".join(f"${v:02X}" for v in ss))
    if not routed:
        return "\n".join(out) + "\n"
    row_remap_count = sum(
        1 for k in kits for s in (k.get("sheets") or [])
        if k["_row"] is not None and s.get("sheet") is None
    )
    sync_remap_count = sum(
        len(runtime_oosg_remaps(k))
        for k in kits
        if k.get("oosg_remaps") and k.get("sync_style") is not None
    )
    exp_pal_count = sum(
        1 for k in kits
        if k.get("expanded_palette") and k.get("sync_style") is not None
    )
    sync_stream_count = sum(
        len(k.get("sync_streams") or [])
        + (
            sum(
                1 for s in (k.get("sheets") or [])
                if k["_row"] is None and hx(s.get("sheet")) is None and hx(s.get("remap_from")) is not None
            )
            if k.get("sync_style") is not None else 0
        )
        for k in kits
        if k.get("sync_style") is not None
    )
    door_frame_style_count = sum(
        1 for k in kits
        if k.get("door_frames") and k.get("sync_style") is not None
    )
    E("WallSel_KitBase:  ; base blockset per kit (row-!WALLSEL_KIT_ROW0)")
    E("  db " + ", ".join(f"${hx(k['base_blockset']):02X}" for k in routed))
    E("WallSel_KitHighPalette:  ; 64 bytes per kit; slot-6 tile index, 0=low/1=high")
    for k in routed:
        high = {hx(c) & 0x3F for s in k.get("sheets", [])
                for c in s.get("high_palette_chars", [])}
        for start in range(0, 64, 16):
            E("  db " + ", ".join("$01" if i in high else "$00"
                                  for i in range(start, start + 16)))
    E("WallSel_RenderMetadata:  ; compiled read-only view of the SAME selector tables")
    E('  db "WSR3"')
    E(f"  dw ${ROOM_COUNT:04X}")
    E(f"  db {len(CLASSES)}, {len(profiles)}, ${KIT_ROW0:02X}, {len(routed)}")
    for label in ("RoomProfile", "Sub1Class", "Sub2Class", "ProfileBase", "SlotSrc",
                  "SlotLen", "Data", "ProfileBlockset", "ProfilePalette", "KitHighPalette"):
        E(f"  dl WallSel_{label}")
    E(f"  db {row_remap_count}, {sync_remap_count}, {exp_pal_count}")
    E("  dl WallSel_ProfileSyncStyle")
    E("  pushns")
    E("  namespace off")
    E("  dl WallSel_RowRemapTable")
    E("  dl WallSel_SyncRemapTable")
    E("  dl WallSel_ExpandedPalTable")
    E(f"  db {sync_stream_count}, {door_frame_style_count}")
    E("  dl WallSel_SyncStreamTable")
    E("  dl WallSel_DoorFrameStyleTable")
    E("  pullns")
    E("")
    E("; Tile types. Called from WallSel_LoadTileAttr with M=8 X=8 (X/Y untouched).")
    E("; Chars $C0-$FF are restored from the ROM table on every room by the")
    E("; selector; $140-$1BF reload per room from the custom attributes. Any other")
    E("; char a kit patches is restored here from the ROM table on every room.")
    sync_tile_kits = [k for k in kits if k["_row"] is None and k.get("sync_style") is not None and k["_types"]]
    extra = sorted({n for k in routed + sync_tile_kits for n in k["_types"]
                    if not (0xC0 <= n < 0x100 or 0x140 <= n < 0x1C0)})
    E("WallSel_RestoreExtra:")
    for n in extra:
        rom_i = n if n < 0x140 else n - 0x80
        E(f"  LDA.l read3($0E97F6)-$C0+${rom_i:03X} : STA.l $7EFE00+${n:03X}")
    E("  RTS")
    for k in routed:
        E(f"WallSel_KitPatch{k['_index']}:  ; {k['kit']}: {len(k['_types'])} chars")
        by_type: dict[int, list[int]] = collections.defaultdict(list)
        for n, t in sorted(k["_types"].items()):
            by_type[t].append(n)
        for t in sorted(by_type):
            E(f"  LDA.b #${t:02X}")
            for n in by_type[t]:
                E(f"  STA.l $7EFE00+${n:03X}")
        E("  RTS")
    E("WallSel_KitPatchPtr:")
    E("  dw " + ", ".join(f"WallSel_KitPatch{k['_index']}" for k in routed))
    sync_style = [0] * ROOM_COUNT
    for p, _doc, _cls, k in words_by_profile:
        st = hx(k.get("sync_style")) if k else None
        if st is not None:
            for r in range(ROOM_COUNT):
                if room_profile[r] == p["id"]:
                    sync_style[r] = st
    E("")
    E("pushpc")
    E(f"org ${SYNC_STYLE_ORG:06X}")
    E("; Light-World sheet-only sync style per room ($00 = none, $80+ = reload 8 BG slots on boundary).")
    E("WallSel_RoomSyncStyle:")
    for i in range(0, ROOM_COUNT, 16):
        E("  db " + ", ".join(f"${v:02X}" for v in sync_style[i:i + 16]))
    E("; Entry/exit M=8 X=8 -> A = sync style for room $A0.")
    E("WallSel_GetSyncStyle:")
    E("  PHP : REP #$30")
    E(f"  LDA.l $7E00A0 : CMP.w #${ROOM_COUNT:04X} : BCS .none")
    E("  TAX")
    E("  SEP #$20")
    E("  LDA.l WallSel_RoomSyncStyle,X")
    E("  PLP")
    E("  CMP.b #$00")
    E("  RTL")
    E(".none")
    E("  PLP")
    E("  LDA.b #$00")
    E("  RTL")
    E("; Sync-style tile types (for kits with private_row=null or light-world sync_style). M=8 X=8.")
    E("WallSel_SyncStyleTileAttr:")
    if sync_tile_kits:
        E("  JSL WallSel_GetSyncStyle")
        grouped_sync: list[tuple[list[int], dict[int, int]]] = []
        sig_index: dict[tuple[tuple[int, int], ...], int] = {}
        for k in sync_tile_kits:
            st = hx(k["sync_style"])
            sig = tuple(sorted(k["_types"].items()))
            if sig in sig_index:
                grouped_sync[sig_index[sig]][0].append(st)
            else:
                sig_index[sig] = len(grouped_sync)
                grouped_sync.append(([st], k["_types"]))
        for s_idx, (styles, tmap) in enumerate(grouped_sync):
            if len(styles) == 1:
                E(f"  CMP.b #${styles[0]:02X} : BEQ + : BRL .sync_tt_next_{s_idx} : +")
            else:
                for st in styles:
                    E(f"  CMP.b #${st:02X} : BEQ .sync_tt_body_{s_idx}")
                E(f"  BRL .sync_tt_next_{s_idx}")
                E(f".sync_tt_body_{s_idx}")
            by_type_s: dict[int, list[int]] = collections.defaultdict(list)
            for n, t in sorted(tmap.items()):
                by_type_s[t].append(n)
            # Runs of >=3 consecutive chars become an X-indexed loop (9 bytes vs 4/char);
            # the bank $62 slice is too small for fully unrolled stores.
            E("  PHX")
            for t in sorted(by_type_s):
                E(f"  LDA.b #${t:02X}")
                chars = by_type_s[t]
                i = 0
                while i < len(chars):
                    j = i
                    while j + 1 < len(chars) and chars[j + 1] == chars[j] + 1 and j - i < 127:
                        j += 1
                    if j - i + 1 >= 3:
                        E(f"  LDX.b #${j - i:02X}")
                        E("  -")
                        E(f"  STA.l $7EFE00+${chars[i]:03X},X : DEX : BPL -")
                    else:
                        for n in chars[i:j + 1]:
                            E(f"  STA.l $7EFE00+${n:03X}")
                    i = j + 1
            E("  PLX")
            E("  RTL")
            E(f".sync_tt_next_{s_idx}")
    E("  RTL")
    E(f"assert pc() <= ${SYNC_STYLE_END:06X}, \"WallSel_RoomSyncStyle exceeded ${SYNC_STYLE_ORG:06X}-${SYNC_STYLE_END - 1:06X}\"")
    E("pullpc")
    return "\n".join(out) + "\n"


def render_kits(bins: dict[Path, bytes] | None = None) -> str:
    """kits.asm: private rows, palettes, sheet streams and their guards."""
    profiles, groups, room_profile, _ = load_config()
    kits = load_kits()
    bound = bind_kits(profiles, kits)
    pid_of = {p["name"]: p["id"] for p in profiles}
    out: list[str] = []
    E = out.append
    E("; GENERATED by Scripts/Generate/gen_wall_profiles.py build - do not edit by hand.")
    E("; Input: Dungeons/Data/kits/*.kit.json. Global scope; included from")
    E("; Dungeons/wall_profile_gfx.asm after Core/gfx_sheet_table.asm.")
    E("; asar evaluates left to right without precedence: keep the parentheses.")
    E("")
    for k in kits:
        E(f"; {k['kit']} ({k.get('inventory_id') or '-'}) [{k['verdict']}]: {k.get('note', '')}")
        for b in k.get("blocked") or []:
            E(f";   blocked {b['item']}: {b['reason']}")
    E("")
    E("; ---- private ids: vanilla spare rows, palette offsets, no room uses them ----")
    for k in kits:
        previews = [r for r in k.get("oosg_remaps", []) if r.get("preview_only")]
        if not previews:
            continue
        # Staged v2 bases retain their room-world table. Source validation alone
        # cannot certify those editor-owned bytes, so inspect them at assembly.
        for flag in sorted({r["_preview_flag"] for r in previews if r["_preview_flag"]}):
            E(f'assert !{flag} == 1, "{k["kit"]} preview binding requires {flag}"')
        E("if !GfxSheet_WorldSelectOwned == 0")
        E("  !wsk_preview = 0")
        E("  while !wsk_preview < read1(GfxSheet_WorldSelect+1)")
        for room in k["rooms"]:
            E(f'    assert read2(GfxSheet_WorldSelectRooms+(!wsk_preview*3)) != ${hx(room):04X} || read1(GfxSheet_WorldSelectRooms+(!wsk_preview*3)+2) == 3, "{k["kit"]} preview binding conflicts with staged room world"')
        E("    !wsk_preview #= !wsk_preview+1")
        E("  endwhile")
        E("endif")
    for r, vb in PRIVATE_ROWS.items():
        a = AA2_ROWS + r * 4
        E(f"assert " + " && ".join(f"read1(${a + i:06X}) == ${v:02X}" for i, v in enumerate(vb))
          + f", \"blockset row ${r:02X} is not the vanilla spare row\"")
    for pid, off in PRIVATE_PALETTES.items():
        E(f"assert read2(${PAL_INDEX + pid:06X}) == ${off:04X}, \"palette ${pid:02X} offset moved\"")
    hdr = "($220000|read2($228000+(!wsk_r*2)))"
    E("!wsk_r = 0")
    E("while !wsk_r < $128")
    E(f"  assert read1({hdr}+2) < ${KIT_ROW0:02X} || read1({hdr}+2) > ${max(PRIVATE_ROWS):02X}, "
      f"\"a room header uses a private kit row\"")
    pal_expr = f"read1($0ED460+(read1({hdr}+1)*4))"
    E(f"  assert " + " && ".join(f"{pal_expr} != ${pid:02X}" for pid in PRIVATE_PALETTES)
      + ", \"a room palette set uses a private kit palette\"")
    E("  !wsk_r #= !wsk_r+1")
    E("endwhile")
    E("")
    routed = [k for k in kits if k["_row"] is not None or k.get("palette") or k.get("share_row_kit") or (k.get("sync_style") is not None and k.get("sheets"))]
    for k in routed:
        sk = k.get("_shared_kit")
        base_bs = hx(k.get("base_blockset") or (sk.get("base_blockset") if sk else None))
        pal_src = k.get("palette") or k.get("_inherited_palette") or k.get("expanded_palette")
        base_pal = hx(pal_src["copy_of"]) if pal_src else None
        pid = pid_of[k["profile"]]
        E(f"; ---- kit {k['kit']} -> profile {pid} {k['profile']} ----")
        for r in (r for r in range(ROOM_COUNT) if room_profile[r] == pid):
            if r >= OOSR2_ROOM_BASE:
                ptr = f"read2($22FE00+${(r - OOSR2_ROOM_BASE) * 2:02X})"
            else:
                ptr = f"read2($228000+${r * 2:03X})"
            h = f"($220000|{ptr})"
            conds = []
            if k["_row"] is not None or sk is not None or k.get("sheets"):
                conds.append(f"read1({h}+2) == ${base_bs:02X}")
            if base_pal is not None:
                conds.append(f"read1($0ED460+(read1({h}+1)*4)) == ${base_pal:02X}")
            if conds:
                if r >= 0x128:
                    E(f"if {ptr} >= $8000")
                    E(f"  assert {' && '.join(conds)}, \"room ${r:03X} header no longer matches kit {k['kit']}\"")
                    E("endif")
                else:
                    E(f"assert {' && '.join(conds)}, \"room ${r:03X} header no longer matches kit {k['kit']}\"")
        if k["_row"] is not None or k.get("sheets"):
            src_a = AA2_ROWS + base_bs * 4
            sheets = {int(s["slot"]): s for s in k.get("sheets") or []}
            for slot, s in sorted(sheets.items()):
                cp = hx(s["copy_of"])
                if slot < 3 and base_bs in MAIN_GROUP_REWRITES:
                    # asar read1 sees the base ROM; the rewrite's own asserts guard the base bytes.
                    base_vals, runtime = MAIN_GROUP_REWRITES[base_bs]
                    if runtime[slot] != cp:
                        raise SystemExit(f"kit {k['kit']} slot {slot}: main group ${base_bs:02X} "
                                         f"loads ${runtime[slot]:02X} at runtime, not ${cp:02X}")
                    E(f"assert read1(${MAIN_GROUPS + base_bs * 8 + slot:06X}) == ${base_vals[slot]:02X}, "
                      f"\"kit {k['kit']} slot {slot}: base main group changed (rewritten to ${cp:02X})\"")
                elif slot < 3:
                    E(f"assert read1(${MAIN_GROUPS + base_bs * 8 + slot:06X}) == ${cp:02X}, "
                      f"\"kit {k['kit']} slot {slot} source is not sheet ${cp:02X}\"")
                else:
                    # Strict: a $00 row byte would show the room's main-group sheet,
                    # which depends on the entrance ($0AA1), so it is not accepted.
                    E(f"assert read1(${src_a + slot - 3:06X}) == ${cp:02X}, "
                      f"\"kit {k['kit']} slot {slot} source is not sheet ${cp:02X}\"")
            if k["_row"] is not None:
                row_a = AA2_ROWS + k["_row"] * 4
                E("pushpc")
                E(f"org ${row_a:06X} ; @hook module=Dungeons kind=data protected_size=4")
                vals = []
                for i in range(4):
                    s = sheets.get(3 + i)
                    if s is None:
                        vals.append(f"read1(${src_a + i:06X})")
                    elif s.get("sheet") is not None:
                        vals.append(f"${hx(s['sheet']):02X}")
                    else:
                        vals.append(f"${hx(s['remap_from']):02X}")
                E("  db " + ", ".join(vals))
                E("pullpc")
        if k.get("palette"):
            p = k["palette"]
            ppid, cp, cp_off = hx(p["id"]), hx(p["copy_of"]), hx(p["copy_offset"])
            E(f"assert read2(${PAL_INDEX + cp:06X}) == ${cp_off:04X}, "
              f"\"kit {k['kit']} palette source ${cp:02X} offset moved\"")
            words: list[str | None] = [None] * PAL_WORDS
            for sp in p["splices"]:
                for i, w in enumerate(sp["words"]):
                    words[sp["first"] + i] = w
            dst = PAL_DATA + PRIVATE_PALETTES[ppid]
            E("pushpc")
            E(f"org ${dst:06X} ; @hook module=Dungeons kind=data protected_size={PAL_WORDS * 2}")
            for i in range(0, PAL_WORDS, 6):
                E("  dw " + ", ".join(
                    w if w else f"read2(${PAL_DATA + cp_off + 2 * j:06X})"
                    for j, w in ((j, words[j]) for j in range(i, min(i + 6, PAL_WORDS)))))
            E(f"assert pc() == ${dst + PAL_WORDS * 2:06X}, \"kit palette must be exactly {PAL_WORDS} words\"")
            E("pullpc")
        E("")
    all_sheets = [(k, s) for k in kits for s in sorted(k.get("sheets") or [], key=lambda s: int(s["slot"]))]
    all_room_sheets = [(k, s) for k in kits for s in (k.get("room_sheets") or [])]
    for k, s in all_room_sheets:
        r, bs, rf, slot = hx(s["room"]), hx(k["base_blockset"]), hx(s["remap_from"]), int(s["slot"])
        ptr = (f"read2(${OOSR2_ROOM_HEADERS:06X}+${(r - OOSR2_ROOM_BASE) * 2:02X})"
               if r >= OOSR2_ROOM_BASE else f"read2($228000+${r * 2:03X})")
        E(f"; ---- kit {k['kit']} -> room ${r:03X} slot {slot} sheet ${rf:02X} ----")
        if r >= 0x128:
            E(f"if {ptr} >= $8000")
            E(f"  assert read1(($220000|{ptr})+2) == ${bs:02X}, \"room ${r:03X} header no longer matches kit {k['kit']}\"")
            E("endif")
        else:
            E(f"assert read1(($220000|{ptr})+2) == ${bs:02X}, \"room ${r:03X} header no longer matches kit {k['kit']}\"")
        E(f"assert read1(${AA2_ROWS + bs * 4 + slot - 3:06X}) == ${rf:02X}, "
          f"\"kit {k['kit']} room ${r:03X} slot {slot} source is not sheet ${rf:02X}\"")
    if all_room_sheets:
        E("")
    all_sync_streams = [
        (k, ss)
        for k in kits
        if k.get("sync_style") is not None
        for ss in (k.get("sync_streams") or [])
    ]
    sheets_by_bank: dict[int, list[tuple[dict, dict]]] = collections.defaultdict(list)
    for k, s in all_sheets:
        sheets_by_bank[sheet_bank(k, s)].append((k, s))
    inline_sync_by_bank: dict[int, list[tuple[dict, dict, str]]] = collections.defaultdict(list)
    for k, ss in all_sync_streams:
        if not ss.get("symbol"):
            sb = hx(k.get("stream_bank")) or 0x45
            lbl = f"WallSel_SyncStream_{k['kit']}_{hx(ss['remap_from']):02x}"
            inline_sync_by_bank[sb].append((k, ss, lbl))
    door_frame_kits = [
        k for k in kits if k.get("door_frames") and k.get("sync_style") is not None
    ]
    if all_sheets or all_sync_streams or door_frame_kits or all_room_sheets:
        E("; ---- kit sheet streams (3bpp LC-LZ2) and their pointer rows ----")
        E("assert GfxSheet_Bank == $23FD00 && GfxSheet_High == $23FE00 && GfxSheet_Low == $23FF00, "
          "\"gfx sheet arrays moved\"")
        E("assert GfxSheet_WindowBank == $5DFC00 && GfxSheet_WindowHigh == $5DFCA0 && GfxSheet_WindowLow == $5DFD40, "
          "\"OOSG window tables moved\"")
        remaps: dict[int, list[tuple[dict, dict, str]]] = collections.defaultdict(list)
        sync_sheet_remaps: list[tuple[int, dict, dict, str]] = []
        oosg_sync_remaps = [
            (hx(k["sync_style"]), om)
            for k in kits
            if k.get("oosg_remaps") and k.get("sync_style") is not None
            for om in runtime_oosg_remaps(k)
        ]
        def _sheet_label(k: dict, s: dict) -> str:
            sid = hx(s.get("sheet"))
            return f"WallSel_KitSheet_{sid:02X}" if sid is not None else f"WallSel_KitRemap_{k['kit']}_slot{int(s['slot'])}"
        for k, s in all_sheets:
            if hx(s.get("sheet")) is None:
                lbl = _sheet_label(k, s)
                if k["_row"] is not None:
                    remaps[k["_row"]].append((k, s, lbl))
                elif k.get("sync_style") is not None:
                    sync_sheet_remaps.append((hx(k["sync_style"]), k, s, lbl))
        sync_stream_table: list[tuple[int, int, str]] = [
            (st, hx(s["remap_from"]), label)
            for st, _k, s, label in sync_sheet_remaps
        ]
        for k, ss in all_sync_streams:
            st = hx(k["sync_style"])
            rf = hx(ss["remap_from"])
            lbl = ss.get("symbol") or f"WallSel_SyncStream_{k['kit']}_{rf:02x}"
            sync_stream_table.append((st, rf, lbl))
        epal_kits = [k for k in kits if k.get("expanded_palette") and k.get("sync_style") is not None]

        def _emit_wsr3_table_sizes() -> None:
            row_count = sum(len(remaps[r]) for r in remaps)
            E(f"!WallSel_RowRemapTableBytes = {row_count * 5}")
            E(f"!WallSel_SyncRemapTableBytes = {len(oosg_sync_remaps) * 4}")
            E(f"!WallSel_ExpandedPalTableBytes = {len(epal_kits) * 4}")
            E(f"!WallSel_SyncStreamTableBytes = {len(sync_stream_table) * 5}")
            E(f"!WallSel_DoorFrameStyleTableBytes = {len(door_frame_kits) * 13}")
            E(f"!WallSel_RoomSheetTableBytes = {len(all_room_sheets) * 6}")

        def _emit_remap_bg() -> None:
            row_entries = [
                (row, hx(s["remap_from"]), label)
                for row in sorted(remaps)
                for _k, s, label in remaps[row]
            ]
            _emit_wsr3_table_sizes()
            E("; ---- WSR3 table-driven kit-row, OOSG, and sync-style stream remaps ----")
            E("WallSel_RemapBg:")
            if row_entries or oosg_sync_remaps or sync_stream_table or all_room_sheets:
                E("  LDA.l $7E001B : BNE .in_uw")
                E("  RTL")
                E(".in_uw")
                E("  PHY : PHX")
                E("  CPX.w #$0100 : BCS .try_sync")
                if all_room_sheets:
                    E("  LDX.w #$0000")
                    E(".room_loop")
                    E("  CPX.w #!WallSel_RoomSheetTableBytes : BCS .rows")
                    E("  LDA.l $7E00A0 : CMP.l WallSel_RoomSheetTable,X : BNE .room_next")
                    E("  LDA.l $7E00A1 : CMP.l WallSel_RoomSheetTable+1,X : BNE .room_next")
                    E("  LDA $01,S")
                    E("  CMP.l WallSel_RoomSheetTable+2,X : BNE .room_next")
                    E("  LDA.l WallSel_RoomSheetTable+3,X : STA.b $C8")
                    E("  LDA.l WallSel_RoomSheetTable+4,X : STA.b $C9")
                    E("  LDA.l WallSel_RoomSheetTable+5,X : STA.b $CA")
                    E("  PLX : PLY : RTL")
                    E(".room_next")
                    E("  INX #6")
                    E("  BRA .room_loop")
                    E(".rows")
                if row_entries:
                    E("  LDX.w #$0000")
                    E(".row_loop")
                    E("  CPX.w #!WallSel_RowRemapTableBytes : BCS .try_sync")
                    E("  LDA.l $7E0AA2")
                    E("  CMP.l WallSel_RowRemapTable,X : BNE .row_next")
                    E("  LDA $01,S")
                    E("  CMP.l WallSel_RowRemapTable+1,X : BNE .row_next")
                    E("  LDA.l WallSel_RowRemapTable+2,X : STA.b $C8")
                    E("  LDA.l WallSel_RowRemapTable+3,X : STA.b $C9")
                    E("  LDA.l WallSel_RowRemapTable+4,X : STA.b $CA")
                    E("  PLX : PLY : RTL")
                    E(".row_next")
                    E("  INX #5")
                    E("  BRA .row_loop")
                E(".try_sync")
                if oosg_sync_remaps or sync_stream_table:
                    E("  LDA.l $7EF3CA : CMP.b #$40 : BNE + : JMP .done")
                    E("+")
                    E("  JSL Oracle_WallSel_GetSyncStyle : BNE + : JMP .done")
                    E("+")
                    E("  PHA")
                    if oosg_sync_remaps:
                        E("  LDX.w #$0000")
                        E(".sync_remap_loop")
                        E("  CPX.w #!WallSel_SyncRemapTableBytes : BCS .try_sync_stream")
                        E("  LDA $01,S")
                        E("  CMP.l WallSel_SyncRemapTable,X : BNE .sync_remap_next")
                        E("  LDA $02,S")
                        E("  CMP.l WallSel_SyncRemapTable+1,X : BNE .sync_remap_next")
                        E("  LDA.l WallSel_SyncRemapTable+3,X")
                        E("  ASL #5")
                        E("  PHA")
                        E("  LDA.l WallSel_SyncRemapTable+2,X")
                        E("  SEC : SBC.b #$DF")
                        E("  CLC : ADC $01,S")
                        E("  STA $01,S")
                        E("  PLA")
                        E("  REP #$20 : AND.w #$00FF : TAX : SEP #$20")
                        E("  LDA.l GfxSheet_WindowLow,X  : STA.b $C8")
                        E("  LDA.l GfxSheet_WindowHigh,X : STA.b $C9")
                        E("  LDA.l GfxSheet_WindowBank,X : STA.b $CA")
                        E("  PLA : PLX : PLY : RTL")
                        E(".sync_remap_next")
                        E("  INX #4")
                        E("  BRA .sync_remap_loop")
                    E(".try_sync_stream")
                    if sync_stream_table:
                        E("  LDX.w #$0000")
                        E(".sync_stream_loop")
                        E("  CPX.w #!WallSel_SyncStreamTableBytes : BCS .done_pop_sync")
                        E("  LDA $01,S")
                        E("  CMP.l WallSel_SyncStreamTable,X : BNE .sync_stream_next")
                        E("  LDA $02,S")
                        E("  CMP.l WallSel_SyncStreamTable+1,X : BNE .sync_stream_next")
                        E("  LDA.l WallSel_SyncStreamTable+2,X : STA.b $C8")
                        E("  LDA.l WallSel_SyncStreamTable+3,X : STA.b $C9")
                        E("  LDA.l WallSel_SyncStreamTable+4,X : STA.b $CA")
                        E("  PLA : PLX : PLY : RTL")
                        E(".sync_stream_next")
                        E("  INX #5")
                        E("  BRA .sync_stream_loop")
                    E(".done_pop_sync")
                    E("  PLA")
                E(".done")
                E("  PLX : PLY : RTL")
            else:
                E("  RTL")

        def _emit_wsr3_tables() -> None:
            E("; ---- WSR3 read-only remap, stream, palette & door-frame metadata tables ----")
            E("WallSel_RowRemapTable:  ; (row, remap_from, dl stream), 5 B/entry")
            for row in sorted(remaps):
                for _k, s, label in remaps[row]:
                    E(f"  db ${row:02X}, ${hx(s['remap_from']):02X} : dl {label}")
            E("WallSel_SyncRemapTable:  ; (sync_style, remap_from, target_sheet, world), 4 B/entry")
            for st, om in oosg_sync_remaps:
                E(f"  db ${st:02X}, ${hx(om['remap_from']):02X}, ${hx(om['oosg_sheet']):02X}, ${int(om.get('world', 3)):02X}")
            E("WallSel_ExpandedPalTable:  ; (sync_style, dl palette_words), 4 B/entry")
            for k in epal_kits:
                E(f"  db ${hx(k['sync_style']):02X} : dl WallSel_ExpandedPal_{k['kit']}")
            E("WallSel_SyncStreamTable:  ; (sync_style, remap_from, dl stream), 5 B/entry")
            for st, rf, lbl in sync_stream_table:
                E(f"  db ${st:02X}, ${rf:02X} : dl {lbl}")
            E("WallSel_RoomSheetTable:  ; (dw room, remap_from, dl stream), 6 B/entry")
            for k, s in all_room_sheets:
                E(f"  dw ${hx(s['room']):04X} : db ${hx(s['remap_from']):02X} : dl {room_sheet_label(k, s)}")
            E("WallSel_DoorFrameStyleTable:  ; (sync_style, dl lookup, grand_exit, stair_up, stair_down), 13 B/entry + $00")
            apron_styles = []
            for k in door_frame_kits:
                st = hx(k["sync_style"])
                df = k["door_frames"]
                grand_exit = df.get("grand_exit_s") or "0"
                if df.get("grand_exit_height") == 8:
                    # DFR1 readers still see the final six rows. APR1 readers
                    # prepend the first two rows from forty bytes earlier.
                    grand_exit += "+40"
                    apron_styles.append(st)
                ptrs = [
                    df["pattern_lookup"],
                    grand_exit,
                    df.get("stair_up_n") or "0",
                    df.get("stair_down_n") or "0",
                ]
                E(f"  db ${st:02X} : dl " + ", ".join(ptrs))
            E("  db $00, $41, $50, $52, $31  ; ASCII APR1, independent of the active text table")
            E(f"WallSel_DoorApronCount: db {len(apron_styles)}")
            E("WallSel_DoorApronStyles:")
            if apron_styles:
                E("  db " + ", ".join(f"${st:02X}" for st in apron_styles))

        def _stream_size(rel_path: str) -> int:
            nonlocal bins
            abs_path = REPO / rel_path
            if bins is not None and abs_path in bins:
                return len(bins[abs_path])
            if abs_path.is_file():
                return abs_path.stat().st_size
            bins = kit_streams()
            if abs_path in bins:
                return len(bins[abs_path])
            raise SystemExit(f"missing kit/sync stream {rel_path}")

        def _bank_items(sb: int) -> list[tuple[str, str, str, int | None]]:
            items: list[tuple[str, str, str, int | None]] = []
            for k, s in sheets_by_bank.get(sb, []):
                items.append((
                    _sheet_label(k, s),
                    f"Dungeons/Data/kits/{stream_name(k, s)}",
                    f"{k['kit']} slot {s['slot']}",
                    s.get("stream_slice", k.get("stream_slice")),
                ))
            for k, s in all_room_sheets:
                if sheet_bank(k, s) == sb:
                    items.append((
                        room_sheet_label(k, s),
                        f"Dungeons/Data/kits/{stream_name(k, s)}",
                        f"{k['kit']} room ${hx(s['room']):03X} slot {s['slot']}",
                        k.get("stream_slice"),
                    ))
            for k, ss, lbl in inline_sync_by_bank.get(sb, []):
                items.append((
                    lbl,
                    ss["stream_file"],
                    f"{k['kit']} sync_style ${hx(k['sync_style']):02X} ${hx(ss['remap_from']):02X}",
                    k.get("stream_slice"),
                ))
            return items

        E("pushpc")
        # WSR3 runtime, expanded palettes, and dispatch tables in Bank $62 ($62DF80-$62FFFF),
        # leaving Bank $63 for D6 streams, S3 door frames and $63BE00-$63FFFF for WallSel_Data.
        E(f"org ${WSR3_BANK_ORG:06X}")
        _emit_remap_bg()
        # Expanded 90-word palettes (used when PRIVATE_PALETTES $1A/$22/$24/$26 are exhausted)
        def _emit_expanded_pal(k: dict) -> None:
            ep = k["expanded_palette"]
            cp, cp_off = hx(ep["copy_of"]), hx(ep["copy_offset"])
            E(f"assert read2(${PAL_INDEX + cp:06X}) == ${cp_off:04X}, "
              f"\"kit {k['kit']} expanded palette source ${cp:02X} offset moved\"")
            words: list[str | None] = [None] * PAL_WORDS
            for sp in ep["splices"]:
                for i, w in enumerate(sp["words"]):
                    words[sp["first"] + i] = w
            E(f"WallSel_ExpandedPal_{k['kit']}:")
            for i in range(0, PAL_WORDS, 6):
                E("  dw " + ", ".join(
                    w if w else f"read2(${PAL_DATA + cp_off + 2 * j:06X})"
                    for j, w in ((j, words[j]) for j in range(i, min(i + 6, PAL_WORDS)))))

        def _epal_bank(k: dict) -> int:
            return hx(k["expanded_palette_bank"]) if k.get("expanded_palette_bank") is not None else 0x62

        for k in epal_kits:
            if _epal_bank(k) == 0x62:
                _emit_expanded_pal(k)
        # Beach Cave keeps the regional wall colors and shares a separate floor and rock palette.
        beach = next(k for k in epal_kits if k["kit"] == "kalyxo_regional_caves")
        beach_stone = dict(beach, kit="beach_cave_stone")
        additions = [
            {"first": 39, "words": ["$1084", "$14E6", "$1D29"]},
            {"first": 30, "words": ["$0C63", "$1908", "$258B", "$31EF"]},
            {"first": 35, "words": ["$216A", "$1908"]},
        ]
        beach_stone["expanded_palette"] = dict(beach["expanded_palette"], splices=beach["expanded_palette"]["splices"] + additions)
        E("; Entry/exit M=8 X=8, A=Y=sync_style ($80+); loads 90 words into $7EC300+$42+$0AA8.")
        E("WallSel_LoadExpandedPal:")
        if epal_kits:
            E("  PHY")
            E("  REP #$10")
            E("  LDX.w #$0000")
            E("  TYA")
            E(".ep_find")
            E("  CPX.w #!WallSel_ExpandedPalTableBytes : BCS .ep_none")
            E("  CMP.l WallSel_ExpandedPalTable,X : BEQ .ep_found")
            E("  INX #4")
            E("  BRA .ep_find")
            E(".ep_none")
            E("  SEP #$10 : PLY : RTL")
            E(".ep_found")
            E("  REP #$20")
            E("  LDA.b $00 : PHA : LDA.b $02 : PHA")
            E("  JSL WallSel_SelectBeachPalette")
            E("  REP #$20")
            E("  LDA.l $7E0AA8 : CLC : ADC.w #$0042 : TAX")
            E("  LDY.w #$0000")
            E("  LDA.w #$0005 : STA.b $08")
            E(".ep_row")
            E("  PHX")
            E("  LDA.w #$000E : STA.b $06")
            E(".ep_col")
            E("  LDA.b [$00],Y")
            E("  STA.l $7EC300,X")
            E("  INY #2 : INX #2")
            E("  DEC.b $06 : BPL .ep_col")
            E("  PLA : CLC : ADC.w #$0020 : TAX")
            E("  DEC.b $08 : BPL .ep_row")
            E("  PLA : STA.b $02 : PLA : STA.b $00")
            E("  SEP #$30 : PLY : RTL")
        else:
            E("  RTL")
        _emit_wsr3_tables()
        for label, rel_path, comment, _slice in _bank_items(0x62):
            E(f"{label}:  ; {comment}")
            E(f"  incbin \"{rel_path}\"")
        E(f"assert pc() <= ${WSR3_BANK_END:06X}, \"bank $62 WSR3/kit streams exceeded ${WSR3_BANK_ORG:06X}-${WSR3_BANK_END - 1:06X}\"")

        for sb in sorted(STREAM_BANK_RANGES):
            if sb == 0x62:
                continue
            items = _bank_items(sb)
            bank_epals = [k for k in epal_kits if _epal_bank(k) == sb]
            if not items and not bank_epals:
                continue
            slices = STREAM_BANK_RANGES[sb]
            if len(slices) == 1:
                s_org, s_end = slices[0]
                E(f"org ${s_org:06X}")
                for label, rel_path, comment, _slice in items:
                    E(f"{label}:  ; {comment}")
                    E(f"  incbin \"{rel_path}\"")
                for k in bank_epals:
                    _emit_expanded_pal(k)
                if sb == 0x64:
                    E("WallSel_SelectBeachPalette:")
                    E("  CPY.w #$008C : BNE .ordinary")
                    E("  LDA.l $7E00A0 : CMP.w #$00FD : BEQ .beach")
                    E("  CMP.w #$00FE : BNE .ordinary")
                    E(".beach")
                    E("  LDA.l $7EF3CA : AND.w #$00FF : BNE .ordinary")
                    E("  LDA.w #WallSel_BeachStonePalette : STA.b $00")
                    E("  SEP #$20 : LDA.b #bank(WallSel_BeachStonePalette) : STA.b $02 : RTL")
                    E(".ordinary")
                    E("  LDA.l WallSel_ExpandedPalTable+1,X : STA.b $00")
                    E("  SEP #$20")
                    E("  LDA.l WallSel_ExpandedPalTable+3,X : STA.b $02")
                    E("  RTL")
                    E("WallSel_BeachStonePalette:")
                    _emit_expanded_pal(beach_stone)
                    E('  incsrc "beach_table_rock.asm"')
                E(f"assert pc() <= ${s_end:06X}, \"bank ${sb:02X} kit streams exceeded ${s_org:06X}-${s_end - 1:06X}\"")
            else:
                slice_bins: list[list[tuple[int, str, str, str]]] = [[] for _ in slices]
                slice_used = [0] * len(slices)
                indexed_items = [(order, label, rel_path, comment, pinned) for order, (label, rel_path, comment, pinned) in enumerate(items)]
                # Reserve explicitly pinned stream_slice items before unpinned first-fit packing.
                for order, label, rel_path, comment, pinned in indexed_items:
                    if pinned is None:
                        continue
                    sz = _stream_size(rel_path)
                    s_org, s_end = slices[pinned]
                    if slice_used[pinned] + sz > s_end - s_org:
                        raise SystemExit(
                            f"bank ${sb:02X} slice {pinned} stream {label} ({sz} B) exceeds ${s_org:06X}-${s_end - 1:06X}"
                        )
                    slice_bins[pinned].append((order, label, rel_path, comment))
                    slice_used[pinned] += sz
                # Keep the first-fit layout when it fits. If a later whole sheet
                # cannot fit, retry earlier choices within the same reserved slices.
                movable = [item for item in indexed_items if item[-1] is None]
                sizes = [_stream_size(item[2]) for item in movable]

                @lru_cache(maxsize=None)
                def place(index, remaining):
                    if index == len(sizes):
                        return ()
                    size = sizes[index]
                    for slot, space in enumerate(remaining):
                        if size <= space:
                            after = list(remaining)
                            after[slot] -= size
                            tail = place(index + 1, tuple(after))
                            if tail is not None:
                                return (slot,) + tail
                    return None

                capacity = tuple(end - start - used for (start, end), used in zip(slices, slice_used))
                placement = place(0, capacity)
                if placement is None:
                    raise SystemExit(f"bank ${sb:02X} kit streams exceed all allocated slices")
                for item, slot in zip(movable, placement):
                    slice_bins[slot].append(item[:4])
                for idx, ((s_org, s_end), bin_items) in enumerate(zip(slices, slice_bins)):
                    if not bin_items:
                        continue
                    bin_items.sort(key=lambda entry: entry[0])
                    E(f"org ${s_org:06X}")
                    for _order, label, rel_path, comment in bin_items:
                        E(f"{label}:  ; {comment}")
                        E(f"  incbin \"{rel_path}\"")
                    E(f"assert pc() <= ${s_end:06X}, \"bank ${sb:02X} slice {idx} kit streams exceeded ${s_org:06X}-${s_end - 1:06X}\"")

        for k, s in all_sheets:
            sid = hx(s.get("sheet"))
            if sid is None:
                continue
            E(f"assert ${sid:02X} < !GfxSheet_Rows, \"kit sheet ${sid:02X} is past the sheet table\"")
            if sid >= 0xDF:
                # Dungeon world (world=3): OOSG window index = 3*32 + (sid - $DF).
                win_idx = OOSG_DUNGEON_WORLD * 32 + (sid - OOSG_WINDOW_BASE)
                for arr, shift in zip(OOSG_WINDOW_ARRAYS, (16, 8, 0)):
                    E(f"org ${arr + win_idx:06X} ; @hook module=Dungeons kind=data protected_size=1")
                    E(f"  db WallSel_KitSheet_{sid:02X}>>{shift}" if shift else f"  db WallSel_KitSheet_{sid:02X}")
            else:
                for arr, shift in ((0x23FD00, 16), (0x23FE00, 8), (0x23FF00, 0)):
                    E(f"org ${arr + sid:06X} ; @hook module=Dungeons kind=data protected_size=1")
                    E(f"  db WallSel_KitSheet_{sid:02X}>>{shift}" if shift else f"  db WallSel_KitSheet_{sid:02X}")
        E("pullpc")
    return "\n".join(out) + "\n"


def sheet_bank(k: dict, s: dict) -> int:
    bank = hx(s.get("stream_bank") or k.get("stream_bank")) or 0x45
    if bank not in STREAM_BANK_RANGES or (bank in SYNC_ONLY_STREAM_BANKS and not k.get("sync_style")):
        raise ValueError(f"{k['kit']} slot {s['slot']}: invalid stream bank ${bank:02X}")
    return bank


def stream_name(k: dict, s: dict) -> str:
    if s.get("room") is not None:
        return f"{k['kit']}.room{hx(s['room']):03X}.slot{int(s['slot'])}.lz2"
    return f"{k['kit']}.slot{int(s['slot'])}.lz2"


def room_sheet_label(k: dict, s: dict) -> str:
    return f"WallSel_RoomSheet_{k['kit']}_{hx(s['room']):03X}_{hx(s['remap_from']):02X}"


def kit_streams() -> dict[Path, bytes]:
    """lz2 stream per kit sheet, rebuilt from the tracked text grid."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import lz2
    import sheet_codec
    out: dict[Path, bytes] = {}
    for k in load_kits():
        for s in (k.get("sheets") or []) + (k.get("room_sheets") or []):
            raw = bytes(sheet_codec.grid_to_sheet(
                sheet_codec.text_to_grid((KITS_DIR / s["source"]).read_text())))
            if hashlib.sha256(raw).hexdigest() != s["decoded_sha256"]:
                raise SystemExit(f"{s['source']}: decoded sheet does not match decoded_sha256")
            compressor = lz2.compress_optimal if s.get("compact_stream") else lz2.compress
            comp = bytes(compressor(raw))
            dec, used = lz2.decompress(comp)
            if dec != raw or used != len(comp):
                raise SystemExit(f"{s['source']}: lz2 round trip failed")
            out[KITS_DIR / stream_name(k, s)] = comp
    return out


def cmd_build(a: argparse.Namespace) -> int:
    # Hand edits (kit_hand_edits.py / hand_edits.json) win over any generator that wrote a
    # slot sheet or words file, and the Yaze pages always show the slot sheets.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import kit_hand_edits
    hand = kit_hand_edits.enforce(REPO, check=a.check)
    if not a.check:
        for m in hand:
            print(m)
    bins = kit_streams()
    texts = {OUT_ASM: render(), KITS_ASM: render_kits(bins)}
    if a.check:
        for m in hand:
            print(f"{m}; run gen_wall_profiles.py build")
        stale = [f for f, t in texts.items() if not f.exists() or f.read_text() != t]
        if hand:
            return 1
        stale += [f for f, b in bins.items() if not f.exists() or f.read_bytes() != b]
        known = set(bins) | {KITS_ASM}
        stale += [f for f in KITS_DIR.glob("*.lz2") if f not in known]
        for f in stale:
            print(f"{f.relative_to(REPO)} is stale; run gen_wall_profiles.py build")
        if stale:
            return 1
        print(f"{OUT_ASM.relative_to(REPO)} + {KITS_ASM.relative_to(REPO)} + "
              f"{len(bins)} kit sheet stream(s) up to date")
        return 0
    KITS_DIR.mkdir(exist_ok=True)
    for f, t in texts.items():
        f.write_text(t)
        print(f"wrote {f.relative_to(REPO)}")
    for f in KITS_DIR.glob("*.lz2"):
        if f not in bins:
            f.unlink()
            print(f"removed stale {f.relative_to(REPO)}")
    for f, b in bins.items():
        f.write_bytes(b)
        print(f"wrote {f.relative_to(REPO)} ({len(b)} bytes)")
    return 0


def verify_palette_ownership(data: bytes) -> dict:
    """Private palettes are selected by WallSel, never an ordinary header.

    Read the final palette-set bytes, not just the input ROM: Sky's source
    override is an example of why an unused input id need not remain unused.
    """
    index = snes_pc(PAL_INDEX)
    headers = snes_pc(ROOM_HEADERS)
    oosr2_headers = snes_pc(OOSR2_ROOM_HEADERS)
    if len(data) < max(index + max(PRIVATE_PALETTES) + 2,
                       headers + min(ROOM_COUNT, OOSR2_ROOM_BASE) * 2,
                       oosr2_headers + max(0, ROOM_COUNT - OOSR2_ROOM_BASE) * 2):
        raise ValueError("ROM is too short for wall-kit palette ownership")
    for pid, expected in PRIVATE_PALETTES.items():
        if rom_word(data, index + pid) != expected:
            raise ValueError(f"private palette ${pid:02X} offset moved")
    for room in range(ROOM_COUNT):
        if room >= OOSR2_ROOM_BASE:
            pointer = rom_word(data, oosr2_headers + (room - OOSR2_ROOM_BASE) * 2)
        else:
            pointer = rom_word(data, headers + room * 2)
        if pointer < 0x8000:
            if room >= 0x128 and pointer == 0x0000:
                continue
            raise ValueError(f"room ${room:03X} header is not mapped ROM")
        header = snes_pc(0x220000 | pointer)
        if header + 3 > len(data):
            raise ValueError(f"room ${room:03X} header is outside ROM")
        palette_set = data[header + 1]
        address = snes_pc(PAL_SETS) + palette_set * 4
        if address >= len(data):
            raise ValueError(f"room ${room:03X} palette set is outside ROM")
        pid = data[address]
        if pid in PRIVATE_PALETTES:
            raise ValueError(f"room ${room:03X} uses private kit palette "
                             f"${pid:02X} through palette set ${palette_set:02X}")
    return {"rooms_checked": ROOM_COUNT,
            "private_palettes": [f"0x{p:02X}" for p in PRIVATE_PALETTES]}


# Kit rows $DF-$FE are written into the OOSG dungeon-world (world 3) window,
# not the global $23FD00 arrays (see render_kits).
# OOSG v2: 5 worlds x 32 slots, plane stride $A0 (Core/gfx_sheet_table.asm).
OOSG_PLANE_STRIDE = 0xA0
OOSG_WINDOW_ARRAYS = (0x5DFC00, 0x5DFC00 + OOSG_PLANE_STRIDE, 0x5DFC00 + 2 * OOSG_PLANE_STRIDE)
OOSG_WINDOW_BASE, OOSG_DUNGEON_WORLD = 0xDF, 3


def kit_sheet_ptr(data: bytes, sid: int) -> int:
    """Return the sheet pointer the dungeon loader uses for a kit row."""
    from sheet_table import ptr
    if sid < OOSG_WINDOW_BASE:
        return ptr(data, sid)
    index = OOSG_DUNGEON_WORLD * 32 + (sid - OOSG_WINDOW_BASE)
    bank, high, low = (data[snes_pc(a + index)] for a in OOSG_WINDOW_ARRAYS)
    return (bank << 16) | (high << 8) | low


# Native draw-table users of private D6 rubble chars $142/$143/$152/$153.
# Verified with z3ed dungeon-object-validate across object sizes and draw
# states. Other dungeons retain their original slot-5 pixels for these props.
D6_RUBBLE_PROP_CHARS = {
    0x03A: (0x142, 0x143, 0x152, 0x153),  # north wall decoration
    0x03B: (0x142, 0x143, 0x152, 0x153),  # south wall decoration
    0x050: (0x152,), 0x07C: (0x142,),     # horizontal/vertical Somaria route
    0x125: (0x153,), 0x13C: (0x142, 0x143, 0x152, 0x153),
    0xF83: (0x153,), 0xF84: (0x143,),     # Somaria spawn/node
    0xFF9: (0x142, 0x143,),
}


def verify_d6_rubble_props(data: bytes, rooms: list[int]) -> int:
    """Check all recorded placements in the two private D6 rock-art kits."""
    from generate_water_gate_runtime_tables import decode_room_object
    sys.path.insert(0, str(REPO / 'Scripts/Rooms'))
    from sky_d8_room_writer import parse_object_stream, PlanError

    table = room_object_table(data, rooms)
    conflicts = []
    for room in rooms:
        entry = snes_pc(table + room * 3)
        raw = int.from_bytes(data[entry:entry + 3], 'little')
        if raw & 0xFFFF < 0x8000 or (raw >> 16) & 0x7F >= 0x7E:
            raise ValueError(f"D6 room ${room:03X} has invalid object pointer ${raw:06X}")
        start = snes_pc(raw)
        try:
            stream = parse_object_stream(data, start, min(len(data), (start | 0x7FFF) + 1))
        except PlanError as exc:
            raise ValueError(f"D6 room ${room:03X}: {exc}") from exc
        for layer, records in enumerate(stream.lists):
            for record in records:
                obj = decode_room_object(*record, layer)
                if obj.obj_id in D6_RUBBLE_PROP_CHARS:
                    chars = "/".join(f"${v:03X}" for v in D6_RUBBLE_PROP_CHARS[obj.obj_id])
                    conflicts.append(f"${room:03X} object ${obj.obj_id:03X} at ({obj.x},{obj.y}) "
                                     f"layer {layer} shares private rubble Tile8 {chars}")
    if conflicts:
        raise ValueError("D6 slot 5 graphics conflict: " + "; ".join(conflicts))
    return len(rooms)


def verify_kit_glyph_ownership(data: bytes) -> dict:
    """Preserve native floors/animation and protect doors in the new mask slot."""
    import lz2
    from sheet_table import decomp, ptr
    doors = door_chars(data)
    sheets_checked = 0
    for kit in load_kits():
        rooms = [hx(r) for r in kit.get("rooms", [])]
        floor_owned = {hx(c) for c in kit.get("floor_in_place", [])}
        protected = (floor_chars(data, rooms) - floor_owned) | set(range(0x1B0, 0x1D0))
        owned = set(kit["_cmap"].values()) | {hx(c) for c in kit.get("in_place", [])} | floor_owned
        for sheet in kit.get("sheets", []):
            sid, source, slot = hx(sheet.get("sheet")), hx(sheet["copy_of"]), sheet["slot"]
            if sid is not None:
                actual = bytes(decomp(data, kit_sheet_ptr(data, sid))[0])
                tag = f"sheet ${sid:02X}"
            else:
                rf = hx(sheet["remap_from"])
                row = kit["_row"]
                bs = hx(kit["base_blockset"])
                if slot < 3:
                    mg_byte = data[snes_pc(MAIN_GROUPS) + bs * 8 + slot]
                    if mg_byte != rf:
                        raise ValueError(f"kit {kit['kit']} blockset ${bs:02X} slot {slot} is ${mg_byte:02X} != remap_from ${rf:02X}")
                else:
                    aa2_row = row if row is not None else bs
                    aa2_byte = data[snes_pc(AA2_ROWS) + aa2_row * 4 + (slot - 3)]
                    if aa2_byte != rf:
                        raise ValueError(f"kit {kit['kit']} row ${aa2_row:02X} slot {slot} is ${aa2_byte:02X} != remap_from ${rf:02X}")
                comp = (KITS_DIR / stream_name(kit, sheet)).read_bytes()
                sb = sheet_bank(kit, sheet)
                spans = STREAM_BANK_RANGES.get(sb)
                if not spans:
                    raise ValueError(f"kit {kit['kit']} unsupported stream_bank ${sb:02X}")
                pinned = sheet.get("stream_slice", kit.get("stream_slice"))
                if pinned is not None:
                    spans = (spans[pinned],)
                if not any(comp in data[snes_pc(s):snes_pc(e)] for s, e in spans):
                    raise ValueError(f"kit {kit['kit']} remap stream {stream_name(kit, sheet)} not in compiled bank ${sb:02X}")
                actual = bytes(lz2.decompress(comp)[0])
                tag = (f"remap row ${row:02X} slot {slot} (${rf:02X})" if row is not None
                       else f"sync remap ${hx(kit['sync_style']):02X} slot {slot} (${rf:02X})")
            original = bytes(decomp(data, ptr(data, source))[0])
            if len(actual) != 1536 or len(original) != 1536:
                raise ValueError(f"kit {kit['kit']} {tag} is not 3bpp")
            if hashlib.sha256(actual).hexdigest() != sheet["decoded_sha256"]:
                raise ValueError(f"kit {kit['kit']} {tag} differs from source")
            high = {hx(c) for c in sheet.get("high_palette_chars", [])}
            for tile in range(64):
                char = slot * 64 + tile
                if char not in high and actual[tile * 24:(tile + 1) * 24] == original[tile * 24:(tile + 1) * 24]:
                    continue
                # Existing slot-3 kit cells predate this admission. Their
                # accepted art is unchanged; the whole global door table also
                # contains unrelated dungeon shapes. Newly allocated slot-6
                # cells conservatively exclude that entire table.
                if char in protected or char not in owned or (slot == 6 and char in doors):
                    raise ValueError(f"kit {kit['kit']} overwrites protected/unowned glyph ${char:03X}")
            sheets_checked += 1
        for rs in kit.get("room_sheets", []):
            # A room-only sheet replaces the whole slot for one room; only the
            # tiles that room still draws (keep_tiles) must match the original.
            rf, slot = hx(rs["remap_from"]), int(rs["slot"])
            bs = hx(kit["base_blockset"])
            aa2_byte = data[snes_pc(AA2_ROWS) + bs * 4 + (slot - 3)]
            if aa2_byte != rf:
                raise ValueError(f"kit {kit['kit']} row ${bs:02X} slot {slot} is ${aa2_byte:02X} != remap_from ${rf:02X}")
            comp = (KITS_DIR / stream_name(kit, rs)).read_bytes()
            sb = sheet_bank(kit, rs)
            if not any(comp in data[snes_pc(s):snes_pc(e)] for s, e in STREAM_BANK_RANGES[sb]):
                raise ValueError(f"kit {kit['kit']} room stream {stream_name(kit, rs)} not in compiled bank ${sb:02X}")
            actual = bytes(lz2.decompress(comp)[0])
            original = bytes(decomp(data, ptr(data, rf))[0])
            tag = f"room ${hx(rs['room']):03X} slot {slot} (${rf:02X})"
            if len(actual) != 1536 or hashlib.sha256(actual).hexdigest() != rs["decoded_sha256"]:
                raise ValueError(f"kit {kit['kit']} {tag} differs from source")
            for tile in (int(i) for i in rs.get("keep_tiles", [])):
                if actual[tile * 24:(tile + 1) * 24] != original[tile * 24:(tile + 1) * 24]:
                    raise ValueError(f"kit {kit['kit']} {tag} changed kept tile {tile}")
            sheets_checked += 1
    return {"kit_sheets_checked": sheets_checked}


def verify_lamp_fill(data: bytes) -> dict:
    # Object $12A and the dark-room flood fill use $1EC on the subscreen.
    # Its blank pixels are functional even when the visible BG has no reference.
    from sheet_table import decomp, ptr
    sheet = decomp(data, ptr(data, 0x0F))[0]
    if len(sheet) != 0x600 or any(sheet[0x2C * 24:0x2D * 24]):
        raise ValueError("shared sheet $0F tile $2C (lamp mask $1EC) must be transparent")
    return {"lamp_fill_char": "0x1EC"}


def cmd_verify_rom(a: argparse.Namespace) -> int:
    try:
        data = Path(a.rom).read_bytes()
        facts = verify_palette_ownership(data)
        facts.update(verify_lamp_fill(data))
        facts.update(verify_kit_glyph_ownership(data))
        rubble_rooms = [hx(room) for kit in load_kits()
                        if kit["kit"] in ("d6_goron_timber", "d6_goron_faceted")
                        for room in kit["rooms"]]
        facts["d6_rubble_rooms_checked"] = verify_d6_rubble_props(data, rubble_rooms)
    except (OSError, ValueError) as error:
        print(f"Wall-kit palette ownership: {error}", file=sys.stderr)
        return 1
    print(json.dumps(facts, sort_keys=True))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("extract", help="read one profile's words from a candidate ROM")
    ex.add_argument("--name", required=True, help="profile name (words file stem)")
    ex.add_argument("--rom", required=True, help="candidate ROM (read only)")
    ex.add_argument("--base", required=True, help="unpatched base ROM for offsets (read only)")
    ex.add_argument("--reference", help="keep only classes whose words differ from this ROM")
    ex.add_argument("--classes", help="comma list of hex objects to keep (default all)")
    ex.add_argument("--note", help="provenance note stored in the words file")
    ex.set_defaults(fn=cmd_extract)
    ek = sub.add_parser("extract-kit", help="fit one candidate wall set into a private row")
    ek.add_argument("--kit", required=True, help="kit name (kit file stem)")
    ek.add_argument("--profile", required=True, help="profile name (words file stem)")
    ek.add_argument("--inventory-id", help="WALL_GFX_INVENTORY id, e.g. N9")
    ek.add_argument("--rom", required=True, help="candidate ROM (read only)")
    ek.add_argument("--base", required=True, help="unpatched base ROM (read only)")
    ek.add_argument("--origin", help="ROM the candidate was cut from: changes the base made "
                                     "after it are blocked, not routed (read only)")
    ek.add_argument("--rooms", required=True, help="comma list of hex room ids")
    ek.add_argument("--traces", required=True, help="dir of <ROOM>-traces.json (z3ed, base ROM)")
    ek.add_argument("--row", type=lambda s: int(s, 16), required=True, help="private row (hex)")
    ek.add_argument("--sheet", type=lambda s: int(s, 16), required=True, help="spare global sheet (hex)")
    ek.add_argument("--palette", type=lambda s: int(s, 16), required=True, help="private palette id*2 (hex)")
    ek.add_argument("--candidate-traces", help="dir of <ROOM>-traces.json traced on the candidate: "
                    "objects outside the carried classes that draw differently are listed as blocked")
    ek.add_argument("--note", help="provenance note")
    ek.add_argument("--protect-floors", action="store_true",
                    help="also keep the kit rooms' floor-fill chars (RoomDraw_DrawFloors) out of the free set")
    ek.set_defaults(fn=cmd_extract_kit)
    bd = sub.add_parser("build", help="emit wall_profiles.asm, kits.asm and kit streams")
    bd.add_argument("--check", action="store_true", help="fail if any output is stale")
    bd.set_defaults(fn=cmd_build)
    vr = sub.add_parser("verify-rom", help="reject compiled room consumers of private palettes")
    vr.add_argument("--rom", required=True, help="compiled ROM (read only)")
    vr.set_defaults(fn=cmd_verify_rom)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
