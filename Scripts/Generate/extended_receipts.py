#!/usr/bin/env python3
"""Generate OOSI declarative extended item receipt ASM + 4BPP held-item icons.

Single source of truth: `Data/items/extended_receipts.json`
Outputs:
  - `Data/graphics/item_receipts/*.4bpp` (128 B 16x16 4BPP held-item frames)
  - `Core/Generated/extended_receipts.asm` (Bank $69 $69E000..$69FFFF dispatcher,
    OOSI v1 discoverable metadata header, tables, write modes, and MVN art loader)

Usage:
  python3 Scripts/Generate/extended_receipts.py          # generate/update files
  python3 Scripts/Generate/extended_receipts.py --check  # verify byte-exact parity
"""
from __future__ import annotations

import argparse
from collections import deque
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = Path(__file__).resolve().parent
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import lz2  # noqa: E402
from menu_icon_overrides import tile_location  # noqa: E402

REGISTRY_PATH = ROOT / "Data/items/extended_receipts.json"
ASM_OUT_PATH = ROOT / "Core/Generated/extended_receipts.asm"

WRITE_MODES = {"set_val": 0, "max_val": 1, "or_bits": 2}

# LW+DW+UW invariant SP-0 (prop=1), SP-1 (prop=2), and SP-4 (prop=4) 4BPP indices:
#   SP-0 (prop=1): 9=white, 11=crimson, 12=coral, 13=outline black, 14=bone/gold
#   SP-1 (prop=2): 9=white, 11=royal blue, 12=sky blue, 13=outline black, 14=gold, 15=bronze, 6=aqua
#   SP-4 (prop=4): 9=white, 10=red, 11=emerald green, 12=bright lime green, 13=outline black, 14=gold, 15=amber
MAGIC_HALF_GRID = [
    "....KKKKKKKK....",
    "...KGGGGGGGGK...",
    "...KWWGGGGGGK...",
    "....KKKKKKKK....",
    ".....KLLLLK.....",
    "...KKAAAAAAKK...",
    "..KWWAAAAAAAAK..",
    "..KWWAAKKAAKKK..",
    "..KAAAKAAKAKAK..",
    "..KAAAKWWKAAAK..",
    "..KAAAKAAKWWAK..",
    "..KAAAKAAKAAAK..",
    "..KDDDAAAAADDK..",
    "...KDDDDDDDDK...",
    "....KKKKKKKK....",
    "................",
]

MAGIC_QUARTER_GRID = [
    "....KKKKKKKK....",
    "...KGGGGGGGGK...",
    "...KWWGGGGGGK...",
    "....KKKKKKKK....",
    ".....KLLLLK.....",
    "...KKLLLLLLKK...",
    "..KWWLLLLLLLLK..",
    "..KWWLLKKLLKKK..",
    "..KLLLKLLKLKLK..",
    "..KLLLKWWKLLLK..",
    "..KLLLKLLKWWLK..",
    "..KLLLKLLKLLLK..",
    "..KDDDLLLLLDDK..",
    "...KDDDDDDDDK...",
    "....KKKKKKKK....",
    "................",
]

MAGIC_CMAP = {".": 0, "K": 13, "W": 9, "G": 14, "B": 15, "L": 12, "D": 11, "A": 6}


def _hx(val: Any) -> int:
    if isinstance(val, int):
        return val
    s = str(val).strip()
    return int(s, 16) if s.lower().startswith("0x") else int(s)


def encode_4bpp_8x8(grid: list[list[int]]) -> bytes:
    assert len(grid) == 8
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        for x in range(8):
            v = grid[y][x] & 0x0F
            bit = 0x80 >> x
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
            if v & 4:
                p2 |= bit
            if v & 8:
                p3 |= bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
        out[16 + y * 2] = p2
        out[16 + y * 2 + 1] = p3
    return bytes(out)


def encode_4bpp_16x16(grid: list[list[int]]) -> bytes:
    """Encode 16x16 indices into ALTTP's 128-byte item-get layout: TL, TR, BL, BR."""
    assert len(grid) == 16 and all(len(row) == 16 for row in grid)
    tl = encode_4bpp_8x8([r[:8] for r in grid[:8]])
    tr = encode_4bpp_8x8([r[8:] for r in grid[:8]])
    bl = encode_4bpp_8x8([r[:8] for r in grid[8:]])
    br = encode_4bpp_8x8([r[8:] for r in grid[8:]])
    return tl + tr + bl + br


def load_menu_sheets() -> dict[int, bytes]:
    sheets: dict[int, bytes] = {}
    for sh in (0x69, 0x6A, 0x6B):
        raw = (ROOT / f"Core/Generated/menu_icons/sheets/spr{sh:02X}.bin").read_bytes()
        dec, _ = lz2.decompress(raw, max_output=0x1000)
        sheets[sh] = dec
    return sheets


def menu_2bpp_to_4bpp(words: list[int], prop: int, sheets: dict[int, bytes]) -> bytes:
    """Convert an approved 2x2 menu-icon tilemap into a crisp 16x16 4BPP held-item sprite.

    Menu icons use color index 3 (opaque black) as the box background, so we flood-fill
    border-connected 0/3 pixels to 4BPP transparent (0) while preserving interior black
    details as outline index 13 and mapping 2BPP primary/highlight colors to LW+DW
    invariant SP-0/SP-1 sprite palette indices.
    """
    raw_ci = [[0] * 16 for _ in range(16)]
    raw_pal = [[0] * 16 for _ in range(16)]
    offsets = ((0, 0), (8, 0), (0, 8), (8, 8))
    for word, (ox, oy) in zip(words, offsets):
        tid = word & 0x03FF
        pal_idx = (word >> 10) & 0x07
        hflip = bool(word & 0x4000)
        vflip = bool(word & 0x8000)
        sh, off = tile_location(tid)
        tb = sheets[sh][off : off + 16]
        for y in range(8):
            p0, p1 = tb[y * 2], tb[y * 2 + 1]
            for x in range(8):
                bit = 7 - x
                ci = ((p0 >> bit) & 1) | (((p1 >> bit) & 1) << 1)
                dx = ox + (7 - x if hflip else x)
                dy = oy + (7 - y if vflip else y)
                raw_ci[dy][dx] = ci
                raw_pal[dy][dx] = pal_idx

    # Flood-fill border-connected background (ci in {0, 3}) to transparent
    bg = [[False] * 16 for _ in range(16)]
    q: deque[tuple[int, int]] = deque()
    for x in range(16):
        for y in (0, 15):
            if raw_ci[y][x] in (0, 3) and not bg[y][x]:
                bg[y][x] = True
                q.append((x, y))
    for y in range(16):
        for x in (0, 15):
            if raw_ci[y][x] in (0, 3) and not bg[y][x]:
                bg[y][x] = True
                q.append((x, y))
    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < 16 and 0 <= ny < 16 and not bg[ny][nx] and raw_ci[ny][nx] in (0, 3):
                bg[ny][nx] = True
                q.append((nx, ny))

    # Map each pixel to LW+DW invariant 4BPP index for the target OAM prop palette
    grid = [[0] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if bg[y][x]:
                grid[y][x] = 0
                continue
            ci = raw_ci[y][x]
            pal = raw_pal[y][x]
            if ci in (0, 3):
                grid[y][x] = 13  # interior dark outline
            elif prop == 1:
                # SP-0 (red/coral/bone/white/black)
                if pal == 0:
                    grid[y][x] = 11 if ci == 1 else 13
                elif pal == 1:
                    grid[y][x] = 11 if ci == 1 else 9
                elif pal in (2, 5):
                    grid[y][x] = 14 if ci == 1 else 9
                elif pal == 3:
                    grid[y][x] = 12 if ci == 1 else 9
                else:
                    grid[y][x] = 14 if ci == 1 else 9
            elif prop == 4:
                # SP-4 (LW+DW+UW invariant emerald/lime green, gold, red, white, black)
                if pal == 0:
                    grid[y][x] = 11 if ci == 1 else 13
                elif pal == 1:
                    grid[y][x] = 10 if ci == 1 else 9
                elif pal in (2, 5):
                    grid[y][x] = 14 if ci == 1 else 9
                elif pal == 7:
                    grid[y][x] = 12 if ci == 1 else 9
                else:
                    grid[y][x] = 11 if ci == 1 else 9
            else:
                # SP-1 (gold/bronze/sky/royal/aqua/white/black)
                if pal == 0:
                    grid[y][x] = 15 if ci == 1 else 13
                elif pal == 1:
                    grid[y][x] = 15 if ci == 1 else 9
                elif pal == 2:
                    grid[y][x] = 14 if ci == 1 else 9
                elif pal == 3:
                    grid[y][x] = 12 if ci == 1 else 9
                elif pal == 4:
                    grid[y][x] = 12 if ci == 1 else 9
                elif pal == 5:
                    grid[y][x] = 15 if ci == 1 else 14
                elif pal == 7:
                    grid[y][x] = 6 if ci == 1 else 9
                else:
                    grid[y][x] = 11 if ci == 1 else 9

    # Add crisp 1-pixel dark outline (13) on transparent neighbors where room permits
    outlined = [row[:] for row in grid]
    for y in range(16):
        for x in range(16):
            if grid[y][x] != 0:
                continue
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < 16 and 0 <= ny < 16 and grid[ny][nx] not in (0, 13):
                    outlined[y][x] = 13
                    break

    # Subtle lower-rim 2-tone frog/emerald shading for SP-4 bright lime (12 -> 11)
    if prop == 4:
        shaded = [row[:] for row in outlined]
        for y in range(16):
            for x in range(16):
                if outlined[y][x] != 12:
                    continue
                if (
                    y >= 11
                    or (y < 15 and outlined[y + 1][x] == 13)
                    or (y >= 7 and x < 15 and outlined[y][x + 1] == 13)
                    or (y >= 7 and x > 0 and outlined[y][x - 1] == 13)
                ):
                    shaded[y][x] = 11
        outlined = shaded
    return encode_4bpp_16x16(outlined)


def build_magic_jar_4bpp(tier: str) -> bytes:
    src = MAGIC_HALF_GRID if tier == "half" else MAGIC_QUARTER_GRID
    grid = [[MAGIC_CMAP[ch] for ch in row] for row in src]
    return encode_4bpp_16x16(grid)


def validate_and_build(reg: dict[str, Any]) -> tuple[dict[Path, bytes], str]:
    base_id = _hx(reg["base_id"])
    max_id = _hx(reg["max_id"])
    gfx_base = _hx(reg["gfx_base_id"])
    assert base_id == 0x4C, f"Expected base_id 0x4C, got 0x{base_id:02X}"
    assert max_id == 0x7F, f"Expected max_id 0x7F, got 0x{max_id:02X}"
    assert gfx_base == 0x39, f"Expected gfx_base_id 0x39, got 0x{gfx_base:02X}"

    receipts = reg["receipts"]
    count = len(receipts)
    assert count >= 2 and base_id + count - 1 <= max_id, f"Invalid receipt count {count}"

    sheets = load_menu_sheets()
    generated_files: dict[Path, bytes] = {}
    gfx_entries: dict[int, tuple[str, str, int]] = {}  # gfx_id -> (label, rel_path, offset)

    rows: list[dict[str, Any]] = []
    for idx, item in enumerate(receipts):
        expected_id = base_id + idx
        rid = _hx(item["id"])
        assert rid == expected_id, f"Receipt IDs must be contiguous from 0x{base_id:02X}; expected 0x{expected_id:02X}, got 0x{rid:02X}"
        gid = _hx(item["gfx_id"])

        if item.get("passthrough"):
            rows.append({
                "id": rid,
                "name": item["name"],
                "symbol": item["symbol"],
                "passthrough": True,
                "gfx_id": gid,
                "sram_addr": 0x7EF340,
                "write_mode": 0,
                "value": 0,
                "prop": 0,
                "width": 0,
                "offset_x": 0,
                "offset_y": 0,
                "overflow_id": 0xFF,
                "message_id": 0xFFFF,
            })
            continue

        sram_addr = _hx(item["sram_addr"])
        assert 0x7EF300 <= sram_addr <= 0x7EF4FD, f"Invalid SRAM addr 0x{sram_addr:06X} for {item['name']}"
        mode_str = item["write_mode"]
        assert mode_str in WRITE_MODES, f"Unknown write_mode {mode_str}"
        mode = WRITE_MODES[mode_str]
        val = _hx(item["value"])
        assert 0 <= val <= 0xFF
        prop = _hx(item["prop"])
        width = _hx(item["width"])
        ox = _hx(item["offset_x"])
        oy = _hx(item["offset_y"])
        ovf = _hx(item["overflow_id"])
        msg = _hx(item["message_id"])
        assert gid >= gfx_base and gid != 0x3B and gid not in gfx_entries, f"Invalid/dup gfx_id 0x{gid:02X}"

        gkind = item["gfx_kind"]
        if gkind == "raw_4bpp":
            rel_path = item["gfx_source"]
            off = _hx(item.get("gfx_offset", 0))
            raw = (ROOT / rel_path).read_bytes()
            assert off + 128 <= len(raw), f"4BPP asset {rel_path} too short for offset {off}"
            gfx_entries[gid] = (f"OOSI_Art_{item['symbol']}", rel_path, off)
        elif gkind == "menu_2bpp":
            words = [_hx(w) for w in item["menu_words"]]
            assert len(words) == 4
            blob = menu_2bpp_to_4bpp(words, prop, sheets)
            rel_path = item["gfx_output"]
            generated_files[ROOT / rel_path] = blob
            gfx_entries[gid] = (f"OOSI_Art_{item['symbol']}", rel_path, 0)
        elif gkind == "magic_jar":
            blob = build_magic_jar_4bpp(item["magic_tier"])
            rel_path = item["gfx_output"]
            generated_files[ROOT / rel_path] = blob
            gfx_entries[gid] = (f"OOSI_Art_{item['symbol']}", rel_path, 0)
        else:
            raise ValueError(f"Unsupported gfx_kind {gkind}")

        rows.append({
            "id": rid,
            "name": item["name"],
            "symbol": item["symbol"],
            "passthrough": False,
            "sram_symbol": item["sram_symbol"],
            "sram_addr": sram_addr,
            "write_mode": mode,
            "value": val,
            "gfx_id": gid,
            "prop": prop,
            "width": width,
            "offset_x": ox,
            "offset_y": oy,
            "overflow_id": ovf,
            "message_id": msg,
        })

    gfx_end = max(gfx_entries.keys()) + 1
    assert gfx_end <= 0x80

    lines: list[str] = [
        "; =============================================================================",
        "; GENERATED by Scripts/Generate/extended_receipts.py from",
        ";   Data/items/extended_receipts.json — DO NOT EDIT BY HAND.",
        ";",
        "; OOSI v1 — Declarative Expanded Item Receipt System ($4C..$7F capacity)",
        "; Resides in Bank $69 ($69:E000..$69:FFFF, 8 KiB) with 0 B Bank $2B usage.",
        "; DBR INVARIANT: Bank $69 (>= $40) does NOT mirror $0000-$1FFF or hardware I/O.",
        "; Every entry preserves caller DBR and reads Bank $69 tables via 24-bit .l.",
        "; =============================================================================",
        "",
        f"!OOSI_BASE     = ${base_id:02X}",
        f"!OOSI_COUNT    = {count}",
        f"!OOSI_END      = ${base_id + count:02X}",
        f"!OOSI_GFX_BASE = ${gfx_base:02X}",
        f"!OOSI_GFX_END  = ${gfx_end:02X}",
        "",
        "; Named receipt ID constants for ASM callers (chests, NPCs, pickups)",
    ]
    for r in rows:
        lines.append(f"OOSI_Receipt_{r['symbol']} = ${r['id']:02X} ; {r['name']}")

    lines.extend([
        "",
        "pushpc",
        "if defined(\"COL21_ITEMS_DEFINED\")",
        "  assert Col21Items_Bank69End <= $69E000, \"Items/col21_items.asm overran OOSI Bank $69 slice ($69E000)\"",
        "endif",
        "org $69E000 ; @manifest-org-bank=$69",
        "",
        "OOSI_Bank69Start:",
        "; Discoverable 16-byte OOSI v1 metadata header for Yaze / z3ed / tooling",
        "OOSI_Header:",
        "  db $4F, $4F, $53, $49         ; +0x00: ASCII \"OOSI\"",
        "  dw $0001                      ; +0x04: schema version (1)",
        "  db !OOSI_BASE                 ; +0x06: base receipt ID ($4C)",
        "  db !OOSI_COUNT                ; +0x07: active receipt count",
        "  dl OOSI_TablesStart : db $00  ; +0x08: 24-bit pointer to metadata tables",
        "  dl OOSI_ArtAddr_Tbl : db $00  ; +0x0C: 24-bit pointer to held-item GFX pointers",
        "assert pc() == $69E010",
        "",
        "; =============================================================================",
        "; 1. DECLARATIVE METADATA TABLES (INDEXED BY item_id - $4C)",
        "; =============================================================================",
        "OOSI_TablesStart:",
    ])

    def emit_byte_tbl(label: str, key: str) -> None:
        lines.append(f"{label}:")
        vals = ", ".join(f"${r[key]:02X}" for r in rows)
        lines.append(f"  db {vals}")

    emit_byte_tbl("OOSI_OffsetY_Tbl", "offset_y")
    emit_byte_tbl("OOSI_OffsetX_Tbl", "offset_x")
    emit_byte_tbl("OOSI_Gfx_Tbl", "gfx_id")
    emit_byte_tbl("OOSI_Width_Tbl", "width")
    emit_byte_tbl("OOSI_Prop_Tbl", "prop")
    emit_byte_tbl("OOSI_Value_Tbl", "value")
    emit_byte_tbl("OOSI_WriteMode_Tbl", "write_mode")
    emit_byte_tbl("OOSI_Overflow_Tbl", "overflow_id")

    lines.append("OOSI_SramAddr_Tbl:")
    sram_vals = ", ".join(f"${r['sram_addr'] & 0xFFFF:04X}" for r in rows)
    lines.append(f"  dw {sram_vals}")

    lines.append("OOSI_Message_Tbl:")
    msg_vals = ", ".join(f"${r['message_id']:04X}" for r in rows)
    lines.append(f"  dw {msg_vals}")

    lines.append("")
    lines.append("; 16-bit Bank $69 pointers for held-item GFX selectors [$39..OOSI_GFX_END-1]")
    lines.append("; ($FFFF marks passthrough slots like $3B Slingshot handled by Items/slingshot.asm)")
    lines.append("OOSI_ArtAddr_Tbl:")
    art_ptrs = []
    for gid in range(gfx_base, gfx_end):
        if gid in gfx_entries:
            art_ptrs.append(gfx_entries[gid][0])
        else:
            art_ptrs.append("$FFFF")
    lines.append("  dw " + ", ".join(art_ptrs))

    lines.extend([
        "",
        "; =============================================================================",
        "; 2. TABLE-DRIVEN RECEIPT READER DISPATCHER (EXACT LEGACY ABI)",
        "; =============================================================================",
        "; Preserves caller M/X, full hidden A high byte on M8, X/Y/DBR/D and all flags",
        "; except N/Z matching the displaced native LDA. Passes $00-$4B and $4E through.",
        "macro OOSI_TableReader(name, old, tbl, reg, scale, is_word)",
        "<name>:",
        "  PHP : REP #$30 : PHA : PHX",
        "if <reg> == 1",
        "  TYX",
        "endif",
        "  CPX.w #(!OOSI_BASE*<scale>) : BCC ?native",
        "  CPX.w #(!OOSI_END*<scale>)  : BCS ?native",
        "  CPX.w #($4E*<scale>)        : BEQ ?native",
        "  TXA : SEC : SBC.w #(!OOSI_BASE*<scale>) : TAX",
        "  LDA $05,S : BIT.w #$0020 : BNE ?ext_byte",
        "if <is_word> == 1",
        "  LDA.l <tbl>, X",
        "else",
        "  LDA.l <tbl>, X : AND.w #$00FF",
        "endif",
        "  STA $03,S : BRA ?restore",
        "?ext_byte:",
        "  SEP #$20",
        "  LDA.l <tbl>, X",
        "  STA $03,S",
        "  REP #$20",
        "  BRA ?restore",
        "?native:",
        "  LDA $05,S : BIT.w #$0020 : BNE ?native_byte",
        "  LDA.l <old>, X : STA $03,S : BRA ?restore",
        "?native_byte:",
        "  SEP #$20 : LDA.l <old>, X : STA $03,S : REP #$20",
        "?restore:",
        "  PLX : PLA : PLP",
        "  PHA : PLA : RTL",
        "endmacro",
        "",
        "%OOSI_TableReader(BombchuReceipt_OffsetY,     $09836C, OOSI_OffsetY_Tbl,     1, 1, 0)",
        "%OOSI_TableReader(BombchuReceipt_OffsetX,     $0983B8, OOSI_OffsetX_Tbl,     1, 1, 0)",
        "%OOSI_TableReader(BombchuReceipt_Gfx,         $098404, OOSI_Gfx_Tbl,         1, 1, 0)",
        "%OOSI_TableReader(BombchuReceipt_WidthY,      $098450, OOSI_Width_Tbl,       1, 1, 0)",
        "%OOSI_TableReader(BombchuReceipt_WidthX,      $098450, OOSI_Width_Tbl,       0, 1, 0)",
        "%OOSI_TableReader(BombchuReceipt_Prop,        $09849C, OOSI_Prop_Tbl,        0, 1, 0)",
        "%OOSI_TableReader(BombchuReceipt_SramLow,     $0984E8, OOSI_SramAddr_Tbl,    0, 2, 0)",
        "%OOSI_TableReader(BombchuReceipt_SramHigh,    $0984E9, OOSI_SramAddr_Tbl+1,  0, 2, 0)",
        "%OOSI_TableReader(BombchuReceipt_Value,       $098580, OOSI_Value_Tbl,       1, 1, 0)",
        "%OOSI_TableReader(BombchuReceipt_Overflow,    $07B528, OOSI_Overflow_Tbl,    1, 1, 0)",
        "%OOSI_TableReader(BombchuReceipt_MessageRead, $08C2DD, OOSI_Message_Tbl,     1, 2, 1)",
        "",
        "; Hook wrappers matching exact displaced spans in Items/bombchu_receipt.asm",
        "BombchuReceipt_LoadLow:",
        "  JSL BombchuReceipt_SramLow : STA.b $00 : RTL",
        "BombchuReceipt_LoadHigh:",
        "  JSL BombchuReceipt_SramHigh : STA.b $01 : RTL",
        "BombchuReceipt_UncleValue:",
        "  JSL BombchuReceipt_Value : STA.b [$00] : RTL",
        "BombchuReceipt_LoadGfx:",
        "  JSL BombchuReceipt_Gfx : STA.b $72 : RTL",
        "BombchuReceipt_LoadOverflow:",
        "  JSL BombchuReceipt_Overflow : STA.b $03 : RTL",
        "BombchuReceipt_LoadOffsetY:",
        "  JSL BombchuReceipt_OffsetY : AND.w #$00FF : RTL",
        "BombchuReceipt_LoadOffsetX:",
        "  JSL BombchuReceipt_OffsetX : AND.w #$00FF : RTL",
        "BombchuReceipt_LoadMessage:",
        "{",
        "  CPY.b #$42 : BNE .table",
        "  LDA.l $7EF34D : AND.w #$00FF : CMP.w #$0002 : BCC .table",
        "  LDA.w #RocsCape_ReceiptMessage",
        "  CMP.w #$FFFF",
        "  RTL",
        ".table",
        "  JSL BombchuReceipt_MessageRead : CMP.w #$FFFF : RTL",
        "}",
        "BombchuReceipt_WidthBranch:",
        "  JSL BombchuReceipt_WidthY",
        "  BEQ .zero",
        "  JML $0988D0",
        ".zero",
        "  JML $0988DC",
        "",
        "; Write-mode-aware main receipt value loader ($09:8637, right before ItemReceipt_KeepGoldstar):",
        ";   mode 0 (set_val): returns table value (N=0) -> ItemReceipt_KeepGoldstar stores to [$00]",
        ";   mode 1 (max_val): returns table value if > [$00], else $FF (N=1 -> skip downgrade)",
        ";   mode 2 (or_bits): ORs mask directly into [$00] and returns $FF (N=1 -> safe for bit 7)",
        "OOSI_LoadValue:",
        "BombchuReceipt_LoadValue:",
        "{",
        "  LDA.b #$7E : STA.b $02",
        "  CPY.b #!OOSI_BASE : BCC .legacy",
        "  CPY.b #!OOSI_END  : BCS .legacy",
        "  CPY.b #$4E        : BEQ .legacy",
        "  PHP : PHX",
        "  SEP #$30",
        "  TYA : SEC : SBC.b #!OOSI_BASE : TAX",
        "  LDA.l OOSI_WriteMode_Tbl, X",
        "  BEQ .mode_set",
        "  CMP.b #$01 : BEQ .mode_max",
        "  ; mode == 2 (or_bits)",
        "  LDA.l OOSI_Value_Tbl, X",
        "  ORA.b [$00]",
        "  STA.b [$00]",
        "  LDA.b #$FF",
        "  BRA .done_mode",
        ".mode_max",
        "  LDA.l OOSI_Value_Tbl, X",
        "  CMP.b [$00]",
        "  BEQ .skip_write",
        "  BCC .skip_write",
        "  BRA .done_mode",
        ".skip_write",
        "  LDA.b #$FF",
        "  BRA .done_mode",
        ".mode_set",
        "  LDA.l OOSI_Value_Tbl, X",
        ".done_mode",
        "  PLX : PLP",
        "  PHA : PLA ; set N/Z from A for ItemReceipt_KeepGoldstar BMI check",
        "  RTL",
        ".legacy",
        "  JML BombchuReceipt_Value",
        "}",
        "",
        "; Held-item 4BPP art loader ($00:D4ED). Copies 128 B into $7E:BD40..$7E:BDBF via MVN.",
        "; Passes $00..$38 (vanilla) and $3B (Slingshot) cleanly to $00:D4F1.",
        "OOSI_LoadArt:",
        "BombchuReceipt_LoadArt:",
        "{",
        "  PHP",
        "  CMP.b #!OOSI_GFX_BASE : BCC .vanilla",
        "  CMP.b #!OOSI_GFX_END  : BCS .vanilla",
        "  CMP.b #$3B            : BEQ .vanilla",
        "  REP #$30 : PHA : PHX : PHY : PHB",
        "  AND.w #$00FF",
        "  SEC : SBC.w #!OOSI_GFX_BASE",
        "  ASL A : TAX",
        "  LDA.l OOSI_ArtAddr_Tbl, X",
        "  CMP.w #$FFFF : BEQ .abort_vanilla",
        "  TAX",
        "  LDY.w #$BD40",
        "  LDA.w #$007F",
        "  MVN $7E, $69",
        "  PLB : PLY : PLX : PLA : PLP",
        "  RTL",
        ".abort_vanilla",
        "  PLB : PLY : PLX : PLA",
        ".vanilla",
        "  PLP",
        "  PHB : PEA.w $0000 : PLB : PLB : PHA",
        "  JML $00D4F1",
        "}",
        "",
        "; =============================================================================",
        "; 3. 128-BYTE 4BPP HELD-ITEM RECEIPT ART BLOB (ALL BANK $69 FOR O(1) MVN)",
        "; =============================================================================",
        "OOSI_ArtBlob:",
    ])

    for gid in sorted(gfx_entries.keys()):
        lbl, rel_path, off = gfx_entries[gid]
        lines.append(f"{lbl}: ; GFX ${gid:02X}")
        lines.append(f"  incbin \"../../{rel_path}\":${off:02X}..${off + 128:02X}")
    lines.extend([
        "OOSI_ArtBlobEnd:",
        "assert (OOSI_ArtBlob>>16) == $69 && ((OOSI_ArtBlobEnd-1)>>16) == $69, \"OOSI 4BPP art blob escaped Bank $69\"",
        "",
        "OOSI_Bank69End:",
        "print \"OOSI Bank69 Free Space: \", dec($6A0000-OOSI_Bank69End), \" bytes\"",
        "assert pc() <= $6A0000, \"Core/Generated/extended_receipts.asm exceeded Bank $69 ($69E000..$69FFFF)\"",
        "pullpc",
        "",
    ])

    return generated_files, "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate OOSI extended receipt ASM and 4BPP icons.")
    ap.add_argument("--check", action="store_true", help="Verify generated outputs match disk byte-for-byte.")
    args = ap.parse_args()

    reg = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    gen_bins, asm_text = validate_and_build(reg)
    asm_bytes = asm_text.encode("utf-8")

    targets: dict[Path, bytes] = {**gen_bins, ASM_OUT_PATH: asm_bytes}
    if args.check:
        mismatches = []
        for path, expected in sorted(targets.items()):
            if not path.is_file() or path.read_bytes() != expected:
                mismatches.append(str(path.relative_to(ROOT)))
        if mismatches:
            print("OOSI drift detected in:", ", ".join(mismatches), file=sys.stderr)
            return 1
        print(f"OOSI check OK ({len(reg['receipts'])} receipts, {len(gen_bins)} generated 4BPP icons).")
        return 0

    for path, content in sorted(targets.items()):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    print(f"Generated {ASM_OUT_PATH.relative_to(ROOT)} + {len(gen_bins)} 4BPP receipt icons ({len(reg['receipts'])} receipts).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
