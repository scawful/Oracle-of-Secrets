#!/usr/bin/env python3
"""Static Sprite-VRAM Collision Audit for Oracle of Secrets (indoor rooms + OW areas).

Read-only ROM + working-tree ASM audit verifying that no active dynamic 4BPP NMI
uploader overwrites OBJ Page 1 ($5000..$5FFF) VRAM rows claimed by any co-located
static sprite or another active dynamic NMI uploader in the same room or OW area.

OBJ Page 1 VRAM layout ($5000..$5FFF, 4 slots x 4 rows, 256 8x8 CHR tiles):
  Slot 0 ($5000..$53FF, CHR $00..$3F): row 0=$5000, row 1=$5100, row 2=$5200, row 3=$5300
  Slot 1 ($5400..$57FF, CHR $40..$7F): row 0=$5400, row 1=$5500, row 2=$5600, row 3=$5700
  Slot 2 ($5800..$5BFF, CHR $80..$BF): row 0=$5800, row 1=$5900, row 2=$5A00, row 3=$5B00
  Slot 3 ($5C00..$5FFF, CHR $C0..$FF): row 0=$5C00, row 1=$5D00, row 2=$5E00, row 3=$5F00

Usage:
  python3 Scripts/Build/check_sprite_vram_collisions.py --rom <path> [--root <repo>]
      [--json] [--out-json <path>] [--verbose]

Exit codes:
  0  Pass (0 unexempted Sprite-VRAM collisions)
  1  Collision(s) detected
  2  Invalid arguments, missing ROM/ASM file, or ASM/ROM parse error
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))

import check_tile16_pins as ctp  # noqa: E402
from dungeon_room_layout import (  # noqa: E402
    LEGACY_ROOM_COUNT,
    V2_BASE,
    RoomLayout,
    lorom_span,
)
import scene_intent_common as sic  # noqa: E402

# ---------------------------------------------------------------------------
# ROM Table Offsets (read-only)
# ---------------------------------------------------------------------------
SPRITE_BLOCKSET_PC = 0x005B57  # $00:DB57 (4 bytes/spriteset; global = byte + $73 if nonzero)
OW_SPR_GFX_PC = 0x007A41       # LW ph0 (+0), LW ph1 (+$40), LW ph2 (+$80), DW (+$80)
SW_SPR_GFX_PC = 0x0166E1       # $02:E6E1 ($80-$9F, 32B)
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)
ROOMS_SPRITE_PTR_PC = 0x04C298  # Operand of LDA.w RoomData_SpritePointers,Y at $09:C297

# Minimum required scenes from 4BPP NMI uploaders (extended dynamically from ASM & ROM)
CORE_INDOOR_ROOMS: tuple[int, ...] = (
    0x00F2,
    0x0101,
    0x0102,
    0x0103,
    0x0104,
    0x0106,
    0x0107,
    0x0108,
    0x010E,
    0x0112,
    0x0114,
    0x0119,
    0x011A,
    0x011F,
)
CORE_OW_AREAS: tuple[int, ...] = (0x00, 0x22, 0x23)


# ---------------------------------------------------------------------------
# VRAM Footprint Helpers
# ---------------------------------------------------------------------------
def vram_range_to_slot_rows(start_word: int, word_len: int) -> dict[int, int]:
    """Convert an OBJ Page 1 VRAM word range [start_word, start_word+word_len)
    into {slot (0..3): 4-bit row_mask (bits 0..3)}."""
    if word_len <= 0:
        return {}
    end_word = start_word + word_len
    slot_rows: dict[int, int] = {}
    for slot in range(4):
        slot_base = 0x5000 + slot * 0x400
        mask = 0
        for row in range(4):
            r_start = slot_base + row * 0x100
            r_end = r_start + 0x100
            if start_word < r_end and end_word > r_start:
                mask |= 1 << row
        if mask:
            slot_rows[slot] = mask
    return slot_rows


def tiles_to_slot_rows(tiles: set[int] | frozenset[int]) -> dict[int, int]:
    """Convert Page 1 8x8 CHR tile IDs ($00..$FF) into {slot: row_mask}."""
    slot_rows: dict[int, int] = {}
    for t in tiles:
        if 0 <= t <= 0xFF:
            slot = (t >> 6) & 0x03
            row = (t >> 4) & 0x03
            slot_rows[slot] = slot_rows.get(slot, 0) | (1 << row)
    return slot_rows


def slot_rows_to_tiles(slot_rows: dict[int, int]) -> frozenset[int]:
    """Expand {slot: row_mask} into the full set of covered Page 1 8x8 CHR tiles."""
    out: set[int] = set()
    for slot, mask in slot_rows.items():
        for row in range(4):
            if mask & (1 << row):
                base = (slot << 6) | (row << 4)
                out.update(range(base, base + 16))
    return frozenset(out)


def row_mask_to_vram_ranges(slot: int, row_mask: int) -> list[str]:
    """Format a slot's row bitmask as compact hex VRAM word ranges, e.g. ['$5D00..$5FFF']."""
    ranges: list[str] = []
    slot_base = 0x5000 + slot * 0x400
    row = 0
    while row < 4:
        if not (row_mask & (1 << row)):
            row += 1
            continue
        start = row
        while row < 4 and (row_mask & (1 << row)):
            row += 1
        end = row - 1
        lo = slot_base + start * 0x100
        hi = slot_base + end * 0x100 + 0xFF
        ranges.append(f"${lo:04X}..${hi:04X}")
    return ranges


def format_slot_rows(slot_rows: dict[int, int]) -> str:
    """Human-readable description of {slot: row_mask}."""
    parts: list[str] = []
    for slot in sorted(slot_rows):
        mask = slot_rows[slot]
        rows = [str(r) for r in range(4) if mask & (1 << r)]
        vram = ",".join(row_mask_to_vram_ranges(slot, mask))
        parts.append(f"Slot {slot} rows {','.join(rows)} ({vram})")
    return "; ".join(parts) if parts else "(none)"


@dataclass(frozen=True)
class SpriteFootprint:
    """VRAM claim for a sprite in a scene (either static reader or dynamic NMI writer)."""

    sprite_id: int
    name: str
    kind: str  # "static" or "dynamic_nmi"
    slot_rows: dict[int, int]  # {slot (0..3): row_mask (bits 0..3)}
    source: str
    tiles: frozenset[int] | None = None  # Exact Page 1 8x8 CHR tiles when tile-carved
    compatible_sheet_sprites: dict[int, frozenset[int]] = field(default_factory=dict)
    # ^ For in-place 4BPP sheet upgrades (e.g. minecart_switch.4bpp built on sheet $82):
    #   {required_static_slot_sheet: frozenset_of_preserved_sprite_ids}

    def effective_tiles(self) -> frozenset[int]:
        if self.tiles is not None:
            return self.tiles
        return slot_rows_to_tiles(self.slot_rows)


# ---------------------------------------------------------------------------
# Declarative Static Sprite VRAM Footprint Table
# (slot 0..3, row mask bits 0..3 for OBJ Page 1 $5000..$5FFF)
#
# Bit encoding for row_mask:
#   bit 0 (0x1) = row 0 ($5x00..$5xFF)   bit 1 (0x2) = row 1 ($5x100..$5x1FF)
#   bit 2 (0x4) = row 2 ($5x200..$5x2FF) bit 3 (0x8) = row 3 ($5x300..$5x3FF)
# ---------------------------------------------------------------------------
ALL_ROWS = 0b1111
ROWS_0_1 = 0b0011
ROWS_0_2 = 0b0111
ROWS_2_3 = 0b1100
ROW_2 = 0b0100

# Page 0 ($4000..$4FFF) or invisible/trigger sprites that never claim OBJ Page 1 ($5000..$5FFF).
PAGE0_SPRITES: dict[int, str] = {
    0x33: "RupeePull",
    0x63: "DebirandoPit",
    0x64: "Debirando",
    0xAC: "Apple",
    0xB7: "DungeonWeb",
    0xC5: "Medusa",
    0xD1: "BunnyBeam_Smoke",
    0xE3: "Fairy",
    0xEB: "HeartPiece",
}

# Verified static sprite footprints from usdasm + Sprites/**/*.asm.
# Note: 16x16 OAM tiles at row r consume both row r and row r+1.
STATIC_SPRITE_FOOTPRINTS: dict[int, dict[str, Any]] = {
    # --- Village / Town / Indoor NPCs ---
    0x07: {
        "name": "BeanVendor_MayorRuul",
        "slot_rows": {2: ALL_ROWS},  # Sprites/NPCs/bean_vendor.asm: $8B..$BC (Page 1 Slot 2)
        "source": "Sprites/NPCs/bean_vendor.asm",
    },
    0x16: {
        "name": "Sahasrahla_Elder",
        "slot_rows": {0: ALL_ROWS},  # usdasm SpriteDraw_Elder ($A0/$A2/$A4 in Slot 2 or $00..$3F Slot 0)
        "alt_slot_rows": {2: ROWS_2_3},
        "source": "usdasm/bank_05.asm SpriteDraw_Elder",
    },
    0x1F: {
        "name": "SickKid",
        "slot_rows": {0: ALL_ROWS},  # usdasm SpriteDraw_SickKid: $0A/$0E/$27/$2E
        "source": "usdasm/bank_0D.asm SpriteDraw_SickKid",
    },
    0x25: {
        "name": "VillageDog",
        "slot_rows": {0: ALL_ROWS},  # Sprites/NPCs/village_dog.asm (sheet 0x9E Slot 0: $02..$3B)
        "source": "Sprites/NPCs/village_dog.asm (sheet $9E)",
    },
    0x28: {
        "name": "DarkWorldHintNPC",
        "slot_rows": {0: ALL_ROWS},  # Vanilla Storyteller / Hint NPC (non-Cat actions 0/1/2/4)
        "source": "usdasm/bank_06.asm Sprite_28",
    },
    0x29: {
        "name": "BlindsHutGuy",
        # usdasm SpriteDraw_BlindsHutGuy ($0D:C401):
        #   head $0C/$0E (16x16 -> Slot 0 rows 0..1 [$0C/$1C,$0E/$1E])
        #   body $CA     (16x16 -> Slot 3 rows 0..1 [$CA/$DA])
        "slot_rows": {0: ROWS_0_1, 3: ROWS_0_1},
        "source": "usdasm/bank_0D.asm SpriteDraw_BlindsHutGuy ($0C/$0E, $CA/$DA)",
    },
    0x2A: {
        "name": "SweepingLady",
        "slot_rows": {2: ROWS_0_1},  # usdasm SpriteDraw_SweepingLady ($0D:C4CB): $8A/$8C/$8E (16x16)
        "source": "usdasm/bank_0D.asm SpriteDraw_SweepingLady",
    },
    0x35: {
        "name": "Innkeeper",
        # usdasm SpriteDraw_Innkeeper ($05:E3CC):
        #   head $C4 (16x16 -> $C4/$D4) + body $CA (16x16 -> $CA/$DA) -> Slot 3 rows 0..1
        "slot_rows": {3: ROWS_0_1},
        "source": "usdasm/bank_05.asm SpriteDraw_Innkeeper ($C4/$D4, $CA/$DA)",
    },
    0x36: {
        "name": "Witch",
        "slot_rows": {2: ALL_ROWS},  # usdasm SpriteDraw_Witch ($05:E509): Slot 2
        "source": "usdasm/bank_05.asm SpriteDraw_Witch",
    },
    0x3B: {
        "name": "BonkItem",
        "slot_rows": {0: ALL_ROWS},  # Slot 0
        "source": "usdasm/bank_06.asm Sprite_3B_BonkItem",
    },
    0x3C: {
        "name": "KidInKak",
        "slot_rows": {2: ALL_ROWS},  # usdasm SpriteDraw_KidInKak ($05:FF9F): $80/$82/$AA
        "source": "usdasm/bank_05.asm SpriteDraw_KidInKak",
    },
    0x3D: {
        "name": "RichardLady_OldSnitch",
        # usdasm SpriteDraw_RaceGameLady ($1A:F8AC): 16x16 $C0/$C2 + $E0/$E2/$E4/$E6/$E8
        # (disjoint from Cucco Mode 4 tile-carved $C4..$CF / $D4..$DF on OW $23)
        "slot_rows": {3: ALL_ROWS},
        "tiles": frozenset(
            list(range(0xC0, 0xC4))
            + list(range(0xD0, 0xD4))
            + list(range(0xE0, 0xEA))
            + list(range(0xF0, 0xFA))
        ),
        "source": "usdasm/bank_1A.asm SpriteDraw_RaceGameLady ($C0/$C2/$E0..$E8)",
    },
    0x3F: {
        "name": "TutorialGuard",
        # usdasm SpriteDraw_TutorialGuard ($05:D60F): $00/$26..$3A (Slot 0) + $40..$64 (Slot 1)
        "slot_rows": {0: ALL_ROWS, 1: ALL_ROWS},
        "source": "usdasm/bank_05.asm SpriteDraw_TutorialGuard",
    },
    0x72: {
        "name": "FairyPondTrigger",
        "slot_rows": {3: ALL_ROWS},  # usdasm SpriteDraw_FairyQueen (Slot 3 sheet $A9)
        "source": "usdasm/bank_06.asm Sprite_72_FairyPond",
    },
    0x75: {
        "name": "BottleMerchant",
        # usdasm SpriteDraw_BottleMerchant ($05:EB87): 16x16 $88, $A2, $AC (Slot 2)
        "slot_rows": {2: ALL_ROWS},
        "tiles": frozenset({
            0x88, 0x89, 0x98, 0x99,
            0xA2, 0xA3, 0xB2, 0xB3,
            0xAC, 0xAD, 0xBC, 0xBD,
        }),
        "source": "usdasm/bank_05.asm SpriteDraw_BottleMerchant ($88/$A2/$AC)",
    },
    0x9E: {
        "name": "Ostrich_VillageDogSheetRef",
        "slot_rows": {0: ALL_ROWS},  # Sheet $9E / Sprite $9E Slot 0
        "source": "Sprites/NPCs/village_dog.asm / Overworld/girl_maku_gfx.asm",
    },
    0x9F: {
        "name": "HauntedGroveRabbit",
        "slot_rows": {2: ALL_ROWS},
        "source": "usdasm Sprite_9F",
    },
    0xB1: {
        "name": "Puffstool",
        "slot_rows": {3: ALL_ROWS},
        "source": "Sprites/Enemies/puffstool.asm",
    },
    0xBB: {
        "name": "ShopMan",
        # usdasm SpriteDraw_Shopkeeper ($05:F8FB): 16x16 $00 ($00/$10) + $10 ($10/$20) -> Slot 0 rows 0..2
        "slot_rows": {0: ROWS_0_2},
        "source": "usdasm/bank_05.asm SpriteDraw_Shopkeeper ($00/$10)",
    },
    0xBC: {
        "name": "Drunkard",
        # usdasm SpriteDraw_Drunkard ($1A:F85C): 16x16 $06/$22 (Slot 0 rows 0..3) + 8x8 $AE/$AF (Slot 2 row 2)
        "slot_rows": {0: ALL_ROWS, 2: ROW_2},
        "source": "usdasm/bank_1A.asm SpriteDraw_Drunkard ($06/$22, $AE/$AF)",
    },
    0xD7: {
        "name": "Vasu",
        # Sprites/NPCs/vasu.asm: sub 0 Vasu uses $00/$20 (Slot 0); sub 1 Blue Snake uses $80 (Slot 2 rows 0..1)
        "slot_rows": {0: ALL_ROWS},
        "subtype_slot_rows": {1: {2: ROWS_0_1}},
        "source": "Sprites/NPCs/vasu.asm",
    },
    0xE8: {
        "name": "MaskSalesman_CurioPeddler",
        # Outdoors / sub!=0 Curio Peddler uses Slot 2 ($80/$82/$84/$A0); indoor sub=0 is dynamic NMI Slot 1
        "slot_rows": {2: ALL_ROWS},
        "source": "Sprites/NPCs/mask_salesman.asm",
    },
    0xF0: {
        "name": "Librarian",
        # Sprites/NPCs/mermaid.asm Sprite_Librarian_Draw: 16x16 $24/$28/$2A -> Slot 0 rows 2..3 (conservatively Slot 0)
        "slot_rows": {0: ALL_ROWS},
        "source": "Sprites/NPCs/mermaid.asm Sprite_Librarian_Draw",
    },
    # --- Overworld / Corridor / Dungeon Enemies & Minecart Room Actors ---
    0x00: {"name": "Raven", "slot_rows": {3: ALL_ROWS}, "source": "usdasm Sprite_00"},
    0x08: {"name": "Octorok", "slot_rows": {2: ALL_ROWS}, "source": "usdasm Sprite_08"},
    0x0B: {"name": "Cucco_Static", "slot_rows": {3: ALL_ROWS}, "source": "usdasm Sprite_0B"},
    0x0D: {"name": "Buzzblob", "slot_rows": {3: ALL_ROWS}, "source": "usdasm Sprite_0D"},
    0x0F: {"name": "Octoballoon", "slot_rows": {2: ALL_ROWS}, "source": "usdasm Sprite_0F"},
    0x15: {"name": "Antifairy", "slot_rows": {0: ALL_ROWS}, "source": "usdasm Sprite_15"},
    0x17: {"name": "Hoarder", "slot_rows": {3: ALL_ROWS}, "source": "usdasm Sprite_17"},
    0x1E: {"name": "CrystalSwitch", "slot_rows": {3: ALL_ROWS}, "source": "usdasm Sprite_1E"},
    0x23: {"name": "RedBari", "slot_rows": {0: ALL_ROWS}, "source": "usdasm Sprite_23"},
    0x24: {"name": "BlueBari", "slot_rows": {0: ALL_ROWS}, "source": "usdasm Sprite_24"},
    0x41: {"name": "BlueSoldier", "slot_rows": {1: ALL_ROWS}, "source": "usdasm Sprite_41"},
    0x42: {"name": "GreenSoldier", "slot_rows": {1: ALL_ROWS}, "source": "usdasm Sprite_42"},
    0x54: {"name": "Lanmolas", "slot_rows": {2: ALL_ROWS}, "source": "usdasm Sprite_54"},
    0x61: {"name": "Beamos", "slot_rows": {2: ALL_ROWS}, "source": "usdasm Sprite_61"},
    0x67: {"name": "WallCannon_VRight", "slot_rows": {0: ALL_ROWS}, "source": "usdasm Sprite_67"},
    0x68: {"name": "WallCannon_HTop", "slot_rows": {0: ALL_ROWS}, "source": "usdasm Sprite_68"},
    0x69: {"name": "WallCannon_HBot", "slot_rows": {0: ALL_ROWS}, "source": "usdasm Sprite_69"},
    0x6D: {"name": "Rat", "slot_rows": {2: ALL_ROWS}, "source": "usdasm Sprite_6D_Rat"},
    0x71: {"name": "Leever", "slot_rows": {2: ALL_ROWS}, "source": "usdasm Sprite_71"},
    0x84: {"name": "RedEyegore", "slot_rows": {2: ALL_ROWS}, "source": "usdasm Sprite_84"},
    0xA4: {
        "name": "PolsVoice",
        "slot_rows": {1: ALL_ROWS},  # Sprites/Enemies/pols_voice.asm: $4E/$6A/$6C/$6E (sheet $82 Slot 1)
        "source": "Sprites/Enemies/pols_voice.asm",
    },
    0xA7: {"name": "Stalfos", "slot_rows": {0: ALL_ROWS}, "source": "usdasm Sprite_A7"},
    0xA8: {
        "name": "AntiKirby",
        "slot_rows": {0: ALL_ROWS},  # Room $00A8 overrides to Slot 3 $B2; Room $00A9 to Slot 1 $B2
        "source": "Sprites/Enemies/anti_kirby / Core/part00.asm",
    },
    0xA9: {"name": "Wolfos", "slot_rows": {2: ALL_ROWS, 3: ALL_ROWS}, "source": "Sprites/Bosses/wolfos.asm"},
    0xAF: {
        "name": "Mineswitch",
        "slot_rows": {1: ROWS_2_3},  # Sprites/Objects/mineswitch.asm: $64/$66 (sheet $82 Slot 1)
        "source": "Sprites/Objects/mineswitch.asm",
    },
    0xCC: {"name": "Booki", "slot_rows": {0: ALL_ROWS}, "source": "Sprites/Enemies/booki.asm"},
    0xCD: {"name": "ThunderGhost", "slot_rows": {0: ALL_ROWS}, "source": "Sprites/Enemies/thunder_ghost.asm"},
    0xF2: {"name": "Goron", "slot_rows": {2: ALL_ROWS}, "source": "Sprites/NPCs/goron.asm"},
}

# ---------------------------------------------------------------------------
# Documented Intentional Known Exceptions
#
# Key: (scope, context_id, writer_sprite_id, victim_sprite_id, slot)
# Every matched exception is surfaced in audit output under `exempted` so
# nothing is silently ignored.
# ---------------------------------------------------------------------------
KNOWN_EXCEPTIONS: dict[tuple[str, int, int, int, int], str] = {}


# ---------------------------------------------------------------------------
# ASM Parsers for Dynamic 4BPP NMI Uploaders
# ---------------------------------------------------------------------------
def _strip_asm_comment(line: str) -> str:
    return line.split(";", 1)[0].strip()


def _extract_brace_block(text: str, label: str) -> str:
    """Extract the `{ ... }` body immediately following `label:` in an ASM file."""
    m = re.search(rf"^{re.escape(label)}:\s*\{{(.*?)^\}}", text, re.M | re.S)
    if not m:
        raise ValueError(f"ASM label block `{label}: {{ ... }}` not found")
    return m.group(1)


def _split_asm_statements(block: str) -> list[str]:
    stmts: list[str] = []
    for raw in block.splitlines():
        clean = _strip_asm_comment(raw)
        if not clean:
            continue
        for part in clean.split(":"):
            p = part.strip()
            if p:
                stmts.append(p)
    return stmts


def _eval_local_context_target(
    stmts: list[str],
    start_label: str,
    live_check_sym: str,
    live_flag: bool,
) -> tuple[bool, int | None]:
    """Simulate a tiny 65816 local branch graph inside Cat/Cucco_IsActiveContext.

    Returns (carry_set, mode_byte_or_None).
    """
    label_idx: dict[str, int] = {}
    for idx, st in enumerate(stmts):
        if st.startswith(".") and " " not in st:
            label_idx[st] = idx

    if start_label not in label_idx:
        raise ValueError(f"Local label `{start_label}` not found in context routine")

    pc = label_idx[start_label] + 1
    acc: int | None = None
    visited = 0
    while pc < len(stmts) and visited < 64:
        visited += 1
        st = stmts[pc]
        if st.startswith(".") and " " not in st:
            pc += 1
            continue
        m_bra = re.match(r"^(?:BRA|JMP)\s+(\.[A-Za-z0-9_]+)$", st, re.I)
        if m_bra:
            tgt = m_bra.group(1)
            if tgt not in label_idx:
                raise ValueError(f"Unknown branch target `{tgt}`")
            pc = label_idx[tgt] + 1
            continue
        m_jsr = re.match(rf"^JSR\s+{re.escape(live_check_sym)}$", st, re.I)
        if m_jsr:
            if pc + 1 < len(stmts):
                m_bcs = re.match(r"^BCS\s+(\.[A-Za-z0-9_]+)$", stmts[pc + 1], re.I)
                if m_bcs:
                    if live_flag:
                        pc = label_idx[m_bcs.group(1)] + 1
                    else:
                        pc += 2
                    continue
            pc += 1
            continue
        m_lda = re.match(r"^LDA(?:\.b)?\s+#\$([0-9A-Fa-f]{2})$", st, re.I)
        if m_lda:
            acc = int(m_lda.group(1), 16)
            pc += 1
            continue
        if re.match(r"^SEC$", st, re.I):
            return (True, acc)
        if re.match(r"^CLC$", st, re.I):
            return (False, None)
        if re.match(r"^RTS$", st, re.I):
            return (False, None)
        pc += 1
    return (False, None)


def parse_cats_cuccos_asm(asm_text: str) -> dict[str, Any]:
    """Parse Cucco_IsActiveContext, Cat_IsActiveContext, Cucco_NmiUpload, and Cat_NmiUpload."""
    cucco_ctx_block = _extract_brace_block(asm_text, "Cucco_IsActiveContext")
    cat_ctx_block = _extract_brace_block(asm_text, "Cat_IsActiveContext")
    cucco_nmi_block = _extract_brace_block(asm_text, "Cucco_NmiUpload")
    cat_nmi_block = _extract_brace_block(asm_text, "Cat_NmiUpload")

    def parse_ctx_dispatch(
        block: str, live_sym: str
    ) -> tuple[dict[int, tuple[int, int]], dict[int, tuple[int, int]]]:
        """Return (ow_modes, uw_modes) mapping id -> (mode_without_other, mode_with_other)."""
        stmts = _split_asm_statements(block)
        ow_targets: dict[int, str] = {}
        uw_targets: dict[int, str] = {}
        section = "pre"
        for i, st in enumerate(stmts):
            if re.match(r"^LDA\.l\s+\$7E008A$", st, re.I):
                section = "ow"
                continue
            if st == ".indoors" or re.match(r"^LDA\.l\s+\$7E00A0$", st, re.I):
                section = "uw"
                continue
            if st.startswith(".") and st not in (".indoors",):
                if section in ("ow", "uw"):
                    section = "post"
                continue
            if section == "ow":
                m_cmp = re.match(r"^CMP(?:\.b)?\s+#\$([0-9A-Fa-f]{2})$", st, re.I)
                if m_cmp and i + 1 < len(stmts):
                    m_beq = re.match(r"^BEQ\s+(\.[A-Za-z0-9_]+)$", stmts[i + 1], re.I)
                    if m_beq:
                        ow_targets[int(m_cmp.group(1), 16)] = m_beq.group(1)
            elif section == "uw":
                m_cmp = re.match(r"^CMP(?:\.w)?\s+#\$([0-9A-Fa-f]{4})$", st, re.I)
                if m_cmp and i + 1 < len(stmts):
                    m_beq = re.match(r"^BEQ\s+(\.[A-Za-z0-9_]+)$", stmts[i + 1], re.I)
                    if m_beq:
                        uw_targets[int(m_cmp.group(1), 16)] = m_beq.group(1)

        ow_modes: dict[int, tuple[int, int]] = {}
        for area_id, tgt in ow_targets.items():
            ok0, m0 = _eval_local_context_target(stmts, tgt, live_sym, False)
            ok1, m1 = _eval_local_context_target(stmts, tgt, live_sym, True)
            if ok0 and ok1 and m0 is not None and m1 is not None:
                ow_modes[area_id] = (m0, m1)

        uw_modes: dict[int, tuple[int, int]] = {}
        for room_id, tgt in uw_targets.items():
            ok0, m0 = _eval_local_context_target(stmts, tgt, live_sym, False)
            ok1, m1 = _eval_local_context_target(stmts, tgt, live_sym, True)
            if ok0 and ok1 and m0 is not None and m1 is not None:
                uw_modes[room_id] = (m0, m1)

        return ow_modes, uw_modes

    cucco_ow, cucco_uw = parse_ctx_dispatch(cucco_ctx_block, "CatCucco_HasLiveCat")
    cat_ow, cat_uw = parse_ctx_dispatch(cat_ctx_block, "CatCucco_HasLiveCucco")

    # Parse Cucco_NmiUpload mode -> (base_word, stage_count)
    cucco_nmi_stmts = _split_asm_statements(cucco_nmi_block)
    cucco_mode_bases: dict[int, int] = {}
    default_cucco_base = 0x5C00
    label_adc_map: dict[str, int] = {}
    cur_lbl: str | None = None
    for st in cucco_nmi_stmts:
        if st.startswith(".") and " " not in st:
            cur_lbl = st
            continue
        m_adc = re.match(r"^ADC\.w\s+#\$([0-9A-Fa-f]{4})$", st, re.I)
        if m_adc:
            val = int(m_adc.group(1), 16)
            if 0x5000 <= val <= 0x5F00:
                if cur_lbl is None or cur_lbl == ".ctx_ok":
                    default_cucco_base = val
                else:
                    label_adc_map[cur_lbl] = val
    for i, st in enumerate(cucco_nmi_stmts):
        if re.match(r"^LDA\.l\s+Cucco_LayoutMode$", st, re.I):
            j = i + 1
            while j + 1 < len(cucco_nmi_stmts):
                m_cmp = re.match(r"^CMP(?:\.b)?\s+#\$([0-9A-Fa-f]{2})$", cucco_nmi_stmts[j], re.I)
                m_beq = re.match(r"^BEQ\s+(\.[A-Za-z0-9_]+)$", cucco_nmi_stmts[j + 1], re.I)
                if m_cmp and m_beq:
                    mode_val = int(m_cmp.group(1), 16)
                    tgt = m_beq.group(1)
                    if tgt in label_adc_map:
                        cucco_mode_bases[mode_val] = label_adc_map[tgt]
                    j += 2
                else:
                    break

    m_c_lim8 = re.search(
        r"^\s*\.limit_8\b.*?CMP\.b\s+#\$(8[0-9A-Fa-f])",
        cucco_nmi_block,
        re.M | re.S,
    )
    m_c_lim4 = re.search(
        r"BEQ\s+\.limit_8\b(.*?)^\s*\.limit_8\b",
        cucco_nmi_block,
        re.M | re.S,
    )
    m_c_lim4_val = (
        re.search(r"CMP\.b\s+#\$(8[0-9A-Fa-f])", m_c_lim4.group(1))
        if m_c_lim4
        else None
    )
    cucco_stages_m0 = (int(m_c_lim8.group(1), 16) - 0x80) if m_c_lim8 else 8
    cucco_stages_other = (int(m_c_lim4_val.group(1), 16) - 0x80) if m_c_lim4_val else 4
    if not (1 <= cucco_stages_m0 <= 8 and 1 <= cucco_stages_other <= 8):
        raise ValueError(
            f"Invalid Cucco NMI stage counts parsed: m0={cucco_stages_m0}, other={cucco_stages_other}"
        )

    cucco_mode_ranges: dict[int, tuple[int, int]] = {}
    cucco_mode_tiles: dict[int, frozenset[int]] = {}
    for mode in range(4):
        base = cucco_mode_bases.get(mode, default_cucco_base)
        stages = cucco_stages_m0 if mode == 0 else cucco_stages_other
        cucco_mode_ranges[mode] = (base, stages * 0x80)

    # Parse Mode 4 tile-carved DMA tables (.mode4_vram / .mode4_len) when present.
    m_m4_vram = re.search(r"\.mode4_vram\s*:\s*dw\s+([^\n;]+)", cucco_nmi_block)
    m_m4_len = re.search(r"\.mode4_len\s*:\s*dw\s+([^\n;]+)", cucco_nmi_block)
    if m_m4_vram and m_m4_len:
        m4_vrams = [int(x, 16) for x in re.findall(r"\$([0-9A-Fa-f]{4})", m_m4_vram.group(1))]
        m4_lens = [int(x, 16) for x in re.findall(r"\$([0-9A-Fa-f]{4})", m_m4_len.group(1))]
        if len(m4_vrams) != len(m4_lens) or not m4_vrams:
            raise ValueError(f"Invalid Cucco Mode 4 tables: vram={m4_vrams}, len={m4_lens}")
        m4_tiles: set[int] = set()
        for vw, blen in zip(m4_vrams, m4_lens):
            wlen = blen // 2
            t0 = (vw - 0x5000) >> 4
            t1 = (vw + wlen - 0x5000) >> 4
            m4_tiles.update(range(t0, t1))
        cucco_mode_tiles[4] = frozenset(m4_tiles)
        lo_w = min(m4_vrams)
        hi_w = max(vw + blen // 2 for vw, blen in zip(m4_vrams, m4_lens))
        cucco_mode_ranges[4] = (lo_w, hi_w - lo_w)

    # Parse Cat_NmiUpload mode -> (base_word, stage_count)
    m_cat_5d = re.search(
        r"^\s*\.vram_5d00\b.*?ADC\.w\s+#\$(5[0-9A-Fa-f]{3})",
        cat_nmi_block,
        re.M | re.S,
    )
    m_cat_5e_seg = re.search(
        r"BEQ\s+\.vram_5d00\b(.*?)^\s*\.vram_5d00\b",
        cat_nmi_block,
        re.M | re.S,
    )
    m_cat_5e = (
        re.search(r"ADC\.w\s+#\$(5[0-9A-Fa-f]{3})", m_cat_5e_seg.group(1))
        if m_cat_5e_seg
        else None
    )
    cat_base_m0 = int(m_cat_5d.group(1), 16) if m_cat_5d else 0x5D00
    cat_base_m1 = int(m_cat_5e.group(1), 16) if m_cat_5e else 0x5E00

    m_cat_lim6 = re.search(
        r"^\s*\.limit_6\b.*?CMP\.b\s+#\$(8[0-9A-Fa-f])",
        cat_nmi_block,
        re.M | re.S,
    )
    m_cat_lim4_seg = re.search(
        r"BEQ\s+\.limit_6\b(.*?)^\s*\.limit_6\b",
        cat_nmi_block,
        re.M | re.S,
    )
    m_cat_lim4 = (
        re.search(r"CMP\.b\s+#\$(8[0-9A-Fa-f])", m_cat_lim4_seg.group(1))
        if m_cat_lim4_seg
        else None
    )
    cat_stages_m0 = (int(m_cat_lim6.group(1), 16) - 0x80) if m_cat_lim6 else 6
    cat_stages_m1 = (int(m_cat_lim4.group(1), 16) - 0x80) if m_cat_lim4 else 4
    if not (1 <= cat_stages_m0 <= 8 and 1 <= cat_stages_m1 <= 8):
        raise ValueError(
            f"Invalid Cat NMI stage counts parsed: m0={cat_stages_m0}, m1={cat_stages_m1}"
        )

    cat_mode_ranges: dict[int, tuple[int, int]] = {
        0: (cat_base_m0, cat_stages_m0 * 0x80),
        1: (cat_base_m1, cat_stages_m1 * 0x80),
    }

    return {
        "cucco_ow": cucco_ow,
        "cucco_uw": cucco_uw,
        "cucco_mode_ranges": cucco_mode_ranges,
        "cucco_mode_tiles": cucco_mode_tiles,
        "cat_ow": cat_ow,
        "cat_uw": cat_uw,
        "cat_mode_ranges": cat_mode_ranges,
    }


def parse_village_cat_prep(asm_text: str) -> dict[str, set[int]]:
    """Parse VillageCat_Prep in Sprites/NPCs/village_animals.asm to find where $28 runs Action 3."""
    block = _extract_brace_block(asm_text, "VillageCat_Prep")
    ow_areas: set[int] = set()
    uw_rooms: set[int] = set()
    for m in re.finditer(r"CMP\.b\s+#\$([0-9A-Fa-f]{2})\s*:\s*BEQ\s+\.cat_action", block):
        ow_areas.add(int(m.group(1), 16))
    for m in re.finditer(r"CMP\.w\s+#\$([0-9A-Fa-f]{4})\s*:\s*BEQ\s+\.cat_ind", block):
        uw_rooms.add(int(m.group(1), 16))
    # Vanilla Action 3 room at index 3 of `.vanilla_rooms` ($011A)
    m_van = re.search(r"\.vanilla_rooms\s*:\s*db\s+([^\n;]+)", block)
    if m_van:
        vals = [int(x, 16) for x in re.findall(r"\$([0-9A-Fa-f]{2})", m_van.group(1))]
        if len(vals) > 3:
            uw_rooms.add(0x0100 | vals[3])
    return {"ow_areas": ow_areas, "uw_rooms": uw_rooms}


def parse_wayward_villager_asm(asm_text: str) -> dict[str, Any]:
    """Parse Slot 1 VRAM range, OW schedule areas, indoor rooms, and soldier thinning LUT."""
    # 1. VRAM range from WaywardNpc_NmiUpload / WaywardNpc_ArbiterStage `.stage_vram`
    m_nmi = re.search(
        r"^WaywardNpc_NmiUpload:.*?^\{(.*?)^\}",
        asm_text,
        re.M | re.S,
    )
    if not m_nmi:
        raise ValueError("ASM label block `WaywardNpc_NmiUpload` not found")
    nmi_block = m_nmi.group(1)
    m_sv = re.search(r"\.stage_vram\s+dw\s+([^\n;]+)", nmi_block)
    if m_sv:
        bases = [int(x, 16) for x in re.findall(r"\$([0-9A-Fa-f]{4})", m_sv.group(1))]
    else:
        bases = [0x5400, 0x5440, 0x5480, 0x54C0, 0x5600, 0x5640, 0x5680, 0x56C0]
    slot_rows: dict[int, int] = {}
    for b in bases:
        # Each stage writes 4 x 64B (32 words) at b, b+$100, b+$20, b+$120
        for off in (0x000, 0x020, 0x100, 0x120):
            for sl, mask in vram_range_to_slot_rows(b + off, 0x20).items():
                slot_rows[sl] = slot_rows.get(sl, 0) | mask

    # 2. Scheduled OW areas from WaywardTravel_ScheduleTable (active for GameState >= 2 -> ph1/ph2)
    ow_areas: set[int] = set()
    m_sched = re.search(
        r"^WaywardTravel_ScheduleTable:(.*?)^\s*db\s+\$FF\b",
        asm_text,
        re.M | re.S,
    )
    if m_sched:
        for m in re.finditer(
            r"^\s*db\s+!Sub_Wayward_[A-Za-z0-9_]+\s*,\s*\$([0-9A-Fa-f]{2})\b",
            m_sched.group(1),
            re.M,
        ):
            ow_areas.add(int(m.group(1), 16))

    # 3. Thinned Slot-1 soldiers ($01) from WaywardTravel_ThinClassLut
    thinned_soldiers: set[int] = set()
    m_lut = re.search(
        r"^WaywardTravel_ThinClassLut:(.*?)^WaywardTravel_ThinClassLut_End:",
        asm_text,
        re.M | re.S,
    )
    if m_lut:
        lut_bytes: list[int] = []
        for raw in m_lut.group(1).splitlines():
            clean = _strip_asm_comment(raw)
            if clean.lower().startswith("db "):
                lut_bytes.extend(int(x, 16) for x in re.findall(r"\$([0-9A-Fa-f]{2})", clean))
        for sid, cls in enumerate(lut_bytes[:256]):
            if cls == 0x01:
                thinned_soldiers.add(sid)

    # 4. Indoor fallback rooms from RanchIndoor_Tick_Long
    indoor_rooms: set[int] = set()
    m_ind = re.search(r"^RanchIndoor_Tick_Long:\s*\{(.*?)^\}", asm_text, re.M | re.S)
    if m_ind:
        for m in re.finditer(r"CMP\.w\s+#\$([0-9A-Fa-f]{4})\s*:\s*BEQ\s+\.room_", m_ind.group(1)):
            indoor_rooms.add(int(m.group(1), 16))

    # 5. ChurchCast_Draw indoor room ($011A)
    church_room: int | None = None
    m_ch = re.search(r"^ChurchCast_Draw:\s*\{(.*?)^\}", asm_text, re.M | re.S)
    if m_ch:
        m_hi = re.search(r"LDA\.b\s+ROOMH\s*:\s*CMP\.b\s+#\$([0-9A-Fa-f]{2})", m_ch.group(1))
        m_lo = re.search(r"LDA\.b\s+ROOM\s*:\s*CMP\.b\s+#\$([0-9A-Fa-f]{2})", m_ch.group(1))
        if m_hi and m_lo:
            church_room = (int(m_hi.group(1), 16) << 8) | int(m_lo.group(1), 16)

    return {
        "slot_rows": slot_rows,
        "ow_areas": ow_areas,
        "thinned_soldiers": thinned_soldiers,
        "indoor_rooms": indoor_rooms,
        "church_room": church_room,
    }


def parse_running_man_asm(asm_text: str) -> dict[str, Any]:
    """Parse RunningMan_IsActiveContext and RunningMan_NmiUpload."""
    ctx_block = _extract_brace_block(asm_text, "RunningMan_IsActiveContext")
    nmi_block = _extract_brace_block(asm_text, "RunningMan_NmiUpload")
    ow_area = 0x00
    m_area = re.search(r"LDA\.l\s+\$7E008A\s*:\s*CMP\.b\s+#\$([0-9A-Fa-f]{2})", ctx_block)
    if m_area:
        ow_area = int(m_area.group(1), 16)
    elif "LDA.l $7E008A : BNE" in ctx_block:
        ow_area = 0x00

    m_base = re.search(r"ADC\.w\s+#\$(5[0-9A-Fa-f]{3})\s*:\s*STA\.w\s+\$2116", nmi_block)
    base = int(m_base.group(1), 16) if m_base else 0x5C00
    m_lim = re.search(
        r"LDA\.l\s+RunningMan_VramState\s*:\s*INC\s+A\s+CMP\.b\s+#\$(8[0-9A-Fa-f])",
        nmi_block,
        re.S,
    )
    stages = (int(m_lim.group(1), 16) - 0x80) if m_lim else 8
    if not (1 <= stages <= 8):
        raise ValueError(f"Invalid RunningMan NMI stage count parsed: {stages}")
    return {
        "ow_areas": {ow_area},
        "vram_start": base,
        "vram_words": stages * 0x80,
        "slot_rows": vram_range_to_slot_rows(base, stages * 0x80),
    }


def parse_minecart_4bpp_asm(asm_text: str) -> dict[str, Any]:
    """Parse Minecart_HasRoomActor and Minecart_NmiUpload."""
    act_block = _extract_brace_block(asm_text, "Minecart_HasRoomActor")
    nmi_block = _extract_brace_block(asm_text, "Minecart_NmiUpload")
    trigger_ids = {int(m.group(1), 16) for m in re.finditer(r"CMP\.b\s+#\$([0-9A-Fa-f]{2})\s*:\s*BEQ\s+\.yes", act_block)}
    if not trigger_ids:
        trigger_ids = {0xA3, 0xB0}
    m_base = re.search(r"ADC\.w\s+#\$(5[0-9A-Fa-f]{3})\s*:\s*STA\.w\s+\$2116", nmi_block)
    base = int(m_base.group(1), 16) if m_base else 0x5400
    m_lim = re.search(
        r"LDA\.l\s+Minecart_VramState\s*:\s*INC\s+A\s+CMP\.b\s+#\$(8[0-9A-Fa-f])",
        nmi_block,
        re.S,
    )
    stages = (int(m_lim.group(1), 16) - 0x80) if m_lim else 8
    if not (1 <= stages <= 8):
        raise ValueError(f"Invalid Minecart NMI stage count parsed: {stages}")
    return {
        "trigger_ids": trigger_ids,
        "vram_start": base,
        "vram_words": stages * 0x80,
        "slot_rows": vram_range_to_slot_rows(base, stages * 0x80),
    }


def parse_blade_brothers_asm(asm_text: str) -> dict[str, Any]:
    """Parse Blade_Prep OW areas and Blade_NmiUpload `.dest` VRAM tile table."""
    prep_block = _extract_brace_block(asm_text, "Blade_Prep")
    nmi_block = _extract_brace_block(asm_text, "Blade_NmiUpload")
    ow_areas = {int(m.group(1), 16) for m in re.finditer(r"CMP\.b\s+#\$([0-9A-Fa-f]{2})", prep_block)}
    m_dest = re.search(r"\.dest\b(.*)", nmi_block, re.S)
    tiles: set[int] = set()
    if m_dest:
        for addr_hex in re.findall(r"\$(5[0-9A-Fa-f]{3})", m_dest.group(1)):
            addr = int(addr_hex, 16)
            if 0x5000 <= addr <= 0x5FF0:
                tiles.add((addr - 0x5000) >> 4)
    return {
        "ow_areas": ow_areas or {0x23, 0xA0},
        "tiles": frozenset(tiles),
        "slot_rows": tiles_to_slot_rows(tiles),
    }


def load_uploader_specs(root: Path) -> dict[str, Any]:
    """Parse all tracked dynamic 4BPP NMI uploader contracts from working-tree ASM."""
    def _read(rel: str) -> str:
        p = root / rel
        if not p.exists():
            raise FileNotFoundError(f"Required ASM file missing: {p}")
        return p.read_text(encoding="utf-8", errors="ignore")

    specs: dict[str, Any] = {
        "cats_cuccos": parse_cats_cuccos_asm(_read("Sprites/NPCs/cats_cuccos_4bpp.asm")),
        "village_cat_prep": parse_village_cat_prep(_read("Sprites/NPCs/village_animals.asm")),
        "wayward": parse_wayward_villager_asm(_read("Sprites/NPCs/wayward_villager.asm")),
        "running_man": parse_running_man_asm(_read("Sprites/NPCs/running_man_4bpp.asm")),
        "minecart": parse_minecart_4bpp_asm(_read("Sprites/Objects/minecart_4bpp.asm")),
        "blade_brothers": parse_blade_brothers_asm(_read("Sprites/NPCs/blade_brothers.asm")),
    }
    return specs


# ---------------------------------------------------------------------------
# Read-Only ROM Sprite List Decoding
# ---------------------------------------------------------------------------
def decode_sprite_blockset(rom: bytes, spriteset: int) -> list[int]:
    """Decode the 4 global sheet IDs loaded into Slots 0..3 for a SpriteBlockset index."""
    base = SPRITE_BLOCKSET_PC + spriteset * 4
    if base + 4 > len(rom):
        return [0, 0, 0, 0]
    return [rom[base + i] + 0x73 if rom[base + i] else 0 for i in range(4)]


def read_ow_area_sprites(rom: bytes, area_id: int, phase: int) -> tuple[list[int], list[tuple[int, int, int, int]]]:
    """Read (loaded_sheets, [(sprite_id, subtype, x, y), ...]) for OW area + phase."""
    capacity, native_tables = ctp._native_table_addresses(rom)
    if area_id >= capacity:
        return [0, 0, 0, 0], []
    if area_id < 0xA0:
        parent = sic.area_parent_id(rom, area_id)
    else:
        parent = rom[native_tables["parent"] + area_id]

    if parent < 0x40:
        sg = rom[OW_SPR_GFX_PC + parent + phase * 0x40]
    elif parent < 0x80:
        sg = rom[OW_SPR_GFX_PC + parent + 0x80]
    elif parent < 0xA0:
        sg = rom[SW_SPR_GFX_PC + (parent - 0x80)]
    else:
        gk = ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2")[phase]
        sg = rom[native_tables[gk] + parent]
    sheets = decode_sprite_blockset(rom, sg)

    if area_id < 0xA0:
        ptr = ctp.read_u16(rom, OW_SPR_PTRS_EXPANDED[phase] + area_id * 2)
        p = ctp.snes_to_pc(0x090000 | ptr) if ptr >= 0x8000 else -1
    else:
        nt_key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[phase]
        tail_bank = native_tables.get("_tail_actor_bank", 0x4C)
        if nt_key in native_tables:
            ptr = ctp.read_u16(rom, native_tables[nt_key] + area_id * 2)
            p = ctp.snes_to_pc((tail_bank << 16) | ptr) if ptr >= 0x8000 else -1
        else:
            p = -1

    sprites: list[tuple[int, int, int, int]] = []
    if p >= 0:
        while p + 2 < len(rom) and rom[p] != 0xFF and len(sprites) < 64:
            sy, sx, sid = rom[p] & 0x3F, rom[p + 1] & 0x3F, rom[p + 2]
            p += 3
            if sid >= 0xF3:
                continue  # OW overlord / boulder spawner
            sprites.append((sid, 0, sx, sy))
    return sheets, sprites


def read_all_indoor_rooms(rom: bytes) -> dict[int, dict[str, Any]]:
    """Read sprite lists and loaded SpriteBlockset sheets for all indoor rooms."""
    layout = RoomLayout.read(rom)
    total_rooms = layout.count
    spr_tbl_pc = lorom_span(rom, 0x090000 | ctp.read_u16(rom, ROOMS_SPRITE_PTR_PC), LEGACY_ROOM_COUNT * 2)
    sprite_tables = [(0, spr_tbl_pc)]
    for start, end, address in (
        (LEGACY_ROOM_COUNT, min(V2_BASE, total_rooms), layout.sprite_table_v1),
        (V2_BASE, total_rooms, layout.sprite_table_v2),
    ):
        if end > start:
            sprite_tables.append((start, lorom_span(rom, address, (end - start) * 2)))

    rooms: dict[int, dict[str, Any]] = {}
    for room_id in range(total_rooms):
        rh = sic.read_room_header(rom, room_id, layout)
        if not rh:
            continue
        ss = rh["spriteset"]
        eff_ss = ss if (room_id == 0x00C9 and ss == 0x22) else (ss + 0x40)
        sheets = decode_sprite_blockset(rom, eff_ss)
        first_room, table = next(row for row in reversed(sprite_tables) if row[0] <= room_id)
        ptr = ctp.read_u16(rom, table + 2 * (room_id - first_room))
        p = ctp.snes_to_pc(0x090000 | ptr) + 1  # skip sort byte
        sprites: list[tuple[int, int, int, int]] = []
        seen = 0
        while p + 2 < len(rom) and rom[p] != 0xFF and seen < 64:
            b0, b1, sid = rom[p], rom[p + 1], rom[p + 2]
            seen += 1
            p += 3
            if sid == 0xE4 and b0 in (0xFD, 0xFE):
                continue  # BigKey/SmallKey drop marker
            if b1 >= 0xE0:
                continue  # Underworld overlord
            subtype = ((b1 >> 5) & 7) | ((b0 & 0x60) >> 2)
            sprites.append((sid, subtype, b1 & 0x1F, b0 & 0x1F))
        rooms[room_id] = {
            "spriteset": ss,
            "effective_spriteset": eff_ss,
            "sheets": sheets,
            "sprites": sprites,
        }
    return rooms


# ---------------------------------------------------------------------------
# Scene Footprint Resolution & Collision Detection
# ---------------------------------------------------------------------------
def _static_footprint_for(
    sid: int,
    subtype: int,
    scope: str,
    context_id: int,
    sheets: list[int],
) -> SpriteFootprint | None:
    if sid in PAGE0_SPRITES:
        return None
    if sid == 0xA8 and scope == "dungeon" and context_id == 0x00A8:
        # Core/part00.asm loads AntiKirby sheet $B2 into unused Slot 3 in Room $00A8
        return SpriteFootprint(
            sprite_id=sid,
            name="AntiKirby_Room00A8",
            kind="static",
            slot_rows={3: ALL_ROWS},
            source="Core/part00.asm (Room $00A8 Slot 3 $B2 override)",
        )
    spec = STATIC_SPRITE_FOOTPRINTS.get(sid)
    if spec is None:
        return None
    slot_rows = spec["slot_rows"]
    sub_map = spec.get("subtype_slot_rows")
    if sub_map and subtype in sub_map:
        slot_rows = sub_map[subtype]
    elif "alt_slot_rows" in spec and sid == 0x16 and sheets and sheets[2] == 0xBF and sheets[0] not in (0xBE, 0xBF):
        slot_rows = spec["alt_slot_rows"]
    return SpriteFootprint(
        sprite_id=sid,
        name=spec["name"],
        kind="static",
        slot_rows=dict(slot_rows),
        source=spec["source"],
        tiles=spec.get("tiles"),
    )


def resolve_scene_footprints(
    scope: str,
    context_id: int,
    phase: int,
    sheets: list[int],
    placed_sprites: list[tuple[int, int, int, int]],
    specs: dict[str, Any],
) -> list[SpriteFootprint]:
    """Resolve all active static + dynamic NMI VRAM footprints for a scene."""
    cc = specs["cats_cuccos"]
    vcat = specs["village_cat_prep"]
    ww = specs["wayward"]
    rm = specs["running_man"]
    mc = specs["minecart"]
    bb = specs["blade_brothers"]

    # Determine whether WaywardVillager ($30) is active in this scene (placed or dynamically scheduled)
    placed_sids = {s[0] for s in placed_sprites}
    wayward_scheduled_ow = scope == "ow" and phase >= 1 and context_id in ww["ow_areas"]
    wayward_scheduled_uw = scope == "dungeon" and context_id in ww["indoor_rooms"]
    has_wayward_30 = (0x30 in placed_sids) or wayward_scheduled_ow or wayward_scheduled_uw

    # WaywardTravel_ThinRoadEnemies clears Slot-1 soldiers ($01) map-wide on active OW areas
    thinned_sids: set[int] = set()
    if scope == "ow" and has_wayward_30:
        thinned_sids = set(ww["thinned_soldiers"])

    # Determine active 4BPP Cat ($28 Action 3) & Cucco ($0B) presence
    has_cucco = 0x0B in placed_sids
    if scope == "ow":
        cat_runs_action3 = context_id in vcat["ow_areas"]
        cucco_ctx = cc["cucco_ow"].get(context_id)
        cat_ctx = cc["cat_ow"].get(context_id)
    else:
        cat_runs_action3 = context_id in vcat["uw_rooms"]
        cucco_ctx = cc["cucco_uw"].get(context_id)
        cat_ctx = cc["cat_uw"].get(context_id)

    has_live_cat = (0x28 in placed_sids) and cat_runs_action3
    cat_4bpp_active = has_live_cat and (cat_ctx is not None)
    cucco_4bpp_active = has_cucco and (cucco_ctx is not None)

    footprints: list[SpriteFootprint] = []
    seen_keys: set[tuple[str, int, int, str]] = set()

    def add_fp(fp: SpriteFootprint, subtype: int = 0) -> None:
        key = (fp.kind, fp.sprite_id, subtype, fp.name)
        if key not in seen_keys:
            seen_keys.add(key)
            footprints.append(fp)

    # 1. Dynamic 4BPP NMI Uploaders
    if cucco_4bpp_active and cucco_ctx is not None:
        mode = cucco_ctx[1] if has_live_cat else cucco_ctx[0]
        base, words = cc["cucco_mode_ranges"][mode]
        m_tiles = cc.get("cucco_mode_tiles", {}).get(mode)
        add_fp(
            SpriteFootprint(
                sprite_id=0x0B,
                name=f"Cucco_4Bpp_Mode{mode}",
                kind="dynamic_nmi",
                slot_rows=tiles_to_slot_rows(m_tiles) if m_tiles is not None else vram_range_to_slot_rows(base, words),
                tiles=m_tiles,
                source=f"Sprites/NPCs/cats_cuccos_4bpp.asm (Cucco_IsActiveContext mode {mode}: ${base:04X}..${base + words - 1:04X})",
            )
        )

    if cat_4bpp_active and cat_ctx is not None:
        mode = cat_ctx[1] if has_cucco else cat_ctx[0]
        base, words = cc["cat_mode_ranges"][mode]
        add_fp(
            SpriteFootprint(
                sprite_id=0x28,
                name=f"Cat_4Bpp_Mode{mode}",
                kind="dynamic_nmi",
                slot_rows=vram_range_to_slot_rows(base, words),
                source=f"Sprites/NPCs/cats_cuccos_4bpp.asm (Cat_IsActiveContext mode {mode}: ${base:04X}..${base + words - 1:04X})",
            )
        )

    if has_wayward_30:
        origin = "placed $30" if 0x30 in placed_sids else "WaywardTravel_ScheduleTable / RanchIndoor_Tick"
        add_fp(
            SpriteFootprint(
                sprite_id=0x30,
                name="WaywardVillager_4Bpp_Slot1",
                kind="dynamic_nmi",
                slot_rows=dict(ww["slot_rows"]),
                source=f"Sprites/NPCs/wayward_villager.asm ({origin})",
            )
        )

    if scope == "dungeon" and ww["church_room"] == context_id and 0x16 in placed_sids:
        add_fp(
            SpriteFootprint(
                sprite_id=0x16,
                name="ChurchCast_4Bpp_Slot1",
                kind="dynamic_nmi",
                slot_rows=dict(ww["slot_rows"]),
                source="Sprites/NPCs/wayward_villager.asm (ChurchCast_Draw)",
            )
        )

    if scope == "ow" and context_id in rm["ow_areas"] and 0x74 in placed_sids:
        add_fp(
            SpriteFootprint(
                sprite_id=0x74,
                name="RunningMan_4Bpp_Slot3",
                kind="dynamic_nmi",
                slot_rows=dict(rm["slot_rows"]),
                source=(
                    f"Sprites/NPCs/running_man_4bpp.asm "
                    f"(${rm['vram_start']:04X}..${rm['vram_start'] + rm['vram_words'] - 1:04X})"
                ),
            )
        )

    if scope == "dungeon" and (placed_sids & mc["trigger_ids"]):
        trig = min(placed_sids & mc["trigger_ids"])
        add_fp(
            SpriteFootprint(
                sprite_id=trig,
                name="Minecart_4Bpp_Slot1",
                kind="dynamic_nmi",
                slot_rows=dict(mc["slot_rows"]),
                source=(
                    f"Sprites/Objects/minecart_4bpp.asm "
                    f"(${mc['vram_start']:04X}..${mc['vram_start'] + mc['vram_words'] - 1:04X})"
                ),
                # minecart_switch.4bpp is built directly over spr0f (sheet $82) and preserves
                # PolsVoice ($A4) + Mineswitch ($AF) + Minecart ($A3) + SwitchTrack ($B0).
                compatible_sheet_sprites={0x82: frozenset({0xA3, 0xA4, 0xAF, 0xB0})},
            )
        )

    if scope == "dungeon" and any(sid == 0xE8 and sub == 0 for sid, sub, _, _ in placed_sprites):
        add_fp(
            SpriteFootprint(
                sprite_id=0xE8,
                name="MaskSalesman_4Bpp_Slot1",
                kind="dynamic_nmi",
                slot_rows={1: ALL_ROWS},
                source="Sprites/NPCs/mask_salesman.asm (MmHms_NmiUpload $5400..$57FF)",
            )
        )

    if scope == "ow" and context_id in bb["ow_areas"] and 0x87 in placed_sids:
        add_fp(
            SpriteFootprint(
                sprite_id=0x87,
                name="BladeBrother_4Bpp_Slot2",
                kind="dynamic_nmi",
                slot_rows=dict(bb["slot_rows"]),
                tiles=bb["tiles"],
                source="Sprites/NPCs/blade_brothers.asm (Blade_NmiUpload tile-carved .dest)",
            )
        )

    # 2. Static Sprites (skip sprites owned/replaced by a dynamic NMI uploader in this scene)
    dynamic_owned_sids: set[int] = set()
    if cucco_4bpp_active:
        dynamic_owned_sids.add(0x0B)
    if cat_4bpp_active:
        dynamic_owned_sids.add(0x28)
    if scope == "ow" and context_id in rm["ow_areas"] and 0x74 in placed_sids:
        dynamic_owned_sids.add(0x74)
    if scope == "dungeon" and (placed_sids & mc["trigger_ids"]):
        dynamic_owned_sids.update(mc["trigger_ids"])
    if scope == "ow" and context_id in bb["ow_areas"] and 0x87 in placed_sids:
        dynamic_owned_sids.add(0x87)
    if scope == "dungeon" and ww["church_room"] == context_id and 0x16 in placed_sids:
        dynamic_owned_sids.add(0x16)

    for sid, sub, _sx, _sy in placed_sprites:
        if sid in thinned_sids or sid in dynamic_owned_sids or sid == 0x30:
            continue
        if sid == 0xE8 and scope == "dungeon" and sub == 0:
            continue  # Handled by MaskSalesman_4Bpp_Slot1 above
        if sid == 0x3D and sub != 0:
            # Powdered-Cucco Malon ($3D sub!=0) renders via WaywardNpc Slot 1
            add_fp(
                SpriteFootprint(
                    sprite_id=0x3D,
                    name="PowderedMalon_4Bpp_Slot1",
                    kind="dynamic_nmi",
                    slot_rows=dict(ww["slot_rows"]),
                    source="Sprites/NPCs/wayward_villager.asm (WaywardNpc_EnsureAndDrawMalon)",
                ),
                subtype=sub,
            )
            continue
        fp = _static_footprint_for(sid, sub, scope, context_id, sheets)
        if fp is not None:
            add_fp(fp, subtype=sub)

    return footprints


def detect_scene_collisions(
    scope: str,
    context_id: int,
    phase: int,
    sheets: list[int],
    footprints: list[SpriteFootprint],
    exceptions: dict[tuple[str, int, int, int, int], str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Detect VRAM row overlaps involving any dynamic NMI writer vs co-located sprites.

    Static sprites are read-only consumers of the scene's loaded SpriteBlockset, so two
    static readers sharing the same static sheet (e.g. Innkeeper $35 + Blind's Hut Guy $29
    both reading $CA/$DA from sheet $C3) do not clobber VRAM. A collision occurs whenever
    a dynamic NMI writer writes to any (slot, row) claimed by another co-located sprite
    (static reader or another dynamic NMI writer).
    """
    exc_table = KNOWN_EXCEPTIONS if exceptions is None else exceptions
    collisions: list[dict[str, Any]] = []
    exempted: list[dict[str, Any]] = []
    seen_pairs: set[tuple[int, str, int, str, int]] = set()

    writers = [fp for fp in footprints if fp.kind == "dynamic_nmi"]
    for w in writers:
        for other in footprints:
            if other is w:
                continue
            # Avoid duplicate reporting of dynamic-vs-dynamic unordered pairs
            if other.kind == "dynamic_nmi" and (other.sprite_id, other.name) < (w.sprite_id, w.name):
                continue

            for slot, w_mask in sorted(w.slot_rows.items()):
                o_mask = other.slot_rows.get(slot, 0)
                overlap_mask = w_mask & o_mask
                if overlap_mask == 0:
                    continue

                # Check compatible-sheet-baked preservation (e.g. minecart_switch.4bpp over $82)
                if other.kind == "static" and slot < len(sheets):
                    compat_ids = w.compatible_sheet_sprites.get(sheets[slot])
                    if compat_ids and other.sprite_id in compat_ids:
                        continue

                # If both footprints declare exact tile sets (tile-carved NMI like BladeBrother
                # vs BottleMerchant), check tile-level intersection before reporting a row clash.
                if w.tiles is not None and other.tiles is not None:
                    slot_tile_lo = slot << 6
                    slot_tile_hi = slot_tile_lo + 0x40
                    w_slot_tiles = {t for t in w.tiles if slot_tile_lo <= t < slot_tile_hi}
                    o_slot_tiles = {t for t in other.tiles if slot_tile_lo <= t < slot_tile_hi}
                    tile_overlap = w_slot_tiles & o_slot_tiles
                    if not tile_overlap:
                        continue
                    overlap_mask = tiles_to_slot_rows(tile_overlap).get(slot, overlap_mask)

                pair_key = (w.sprite_id, w.name, other.sprite_id, other.name, slot)
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)

                rec = {
                    "scope": scope,
                    "context_id": f"0x{context_id:04X}" if scope == "dungeon" else f"0x{context_id:02X}",
                    "phase": phase if scope == "ow" else None,
                    "slot": slot,
                    "overlap_row_mask": f"0b{overlap_mask:04b}",
                    "overlap_rows": [r for r in range(4) if overlap_mask & (1 << r)],
                    "overlap_vram": row_mask_to_vram_ranges(slot, overlap_mask),
                    "writer": {
                        "sprite_id": f"0x{w.sprite_id:02X}",
                        "name": w.name,
                        "footprint": format_slot_rows(w.slot_rows),
                        "source": w.source,
                    },
                    "victim": {
                        "sprite_id": f"0x{other.sprite_id:02X}",
                        "name": other.name,
                        "kind": other.kind,
                        "footprint": format_slot_rows(other.slot_rows),
                        "source": other.source,
                    },
                    "loaded_sheets": [f"0x{s:02X}" for s in sheets],
                }

                exc_key = (scope, context_id, w.sprite_id, other.sprite_id, slot)
                rev_exc_key = (scope, context_id, other.sprite_id, w.sprite_id, slot)
                reason = exc_table.get(exc_key) or exc_table.get(rev_exc_key)
                if reason:
                    rec["exception_reason"] = reason
                    exempted.append(rec)
                else:
                    collisions.append(rec)

    return collisions, exempted


# ---------------------------------------------------------------------------
# Full ROM + Working-Tree ASM Audit Runner
# ---------------------------------------------------------------------------
def audit_sprite_vram_collisions(
    rom: bytes,
    root: Path = ROOT,
    *,
    specs_override: dict[str, Any] | None = None,
    include_minecart_rooms: bool = True,
    exceptions: dict[tuple[str, int, int, int, int], str] | None = None,
) -> dict[str, Any]:
    """Run the complete indoor + OW Sprite-VRAM collision audit."""
    specs = specs_override if specs_override is not None else load_uploader_specs(root)
    cc = specs["cats_cuccos"]
    ww = specs["wayward"]
    rm = specs["running_man"]
    mc = specs["minecart"]

    all_rooms = read_all_indoor_rooms(rom)

    # Build target indoor room list: all 4BPP uploader rooms + core rooms + minecart/wayward/HMS rooms
    target_rooms: set[int] = set(CORE_INDOOR_ROOMS)
    target_rooms.update(cc["cucco_uw"].keys())
    target_rooms.update(cc["cat_uw"].keys())
    target_rooms.update(ww["indoor_rooms"])
    if ww["church_room"] is not None:
        target_rooms.add(ww["church_room"])

    for rid, rdata in all_rooms.items():
        sids = {s[0] for s in rdata["sprites"]}
        if include_minecart_rooms and (sids & mc["trigger_ids"]):
            target_rooms.add(rid)
        if 0x30 in sids:
            target_rooms.add(rid)
        if any(sid == 0xE8 and sub == 0 for sid, sub, _, _ in rdata["sprites"]):
            target_rooms.add(rid)

    # Build target OW area list: core village/ranch areas + all areas referenced by uploaders
    target_ow_areas: set[int] = set(CORE_OW_AREAS)
    target_ow_areas.update(cc["cucco_ow"].keys())
    target_ow_areas.update(cc["cat_ow"].keys())
    target_ow_areas.update(rm["ow_areas"])
    target_ow_areas.update(ww["ow_areas"])

    collisions: list[dict[str, Any]] = []
    exempted: list[dict[str, Any]] = []
    scenes_audited: list[dict[str, Any]] = []

    # 1. Audit indoor rooms
    for rid in sorted(target_rooms):
        rdata = all_rooms.get(rid)
        if rdata is None:
            continue
        sheets = rdata["sheets"]
        placed = rdata["sprites"]
        fps = resolve_scene_footprints("dungeon", rid, -1, sheets, placed, specs)
        cols, excs = detect_scene_collisions("dungeon", rid, -1, sheets, fps, exceptions=exceptions)
        collisions.extend(cols)
        exempted.extend(excs)
        scenes_audited.append({
            "scope": "dungeon",
            "context_id": f"0x{rid:04X}",
            "spriteset": f"0x{rdata['spriteset']:02X}",
            "loaded_sheets": [f"0x{s:02X}" for s in sheets],
            "placed_sprites": [f"0x{s[0]:02X}.{s[1]}" for s in placed],
            "footprints": [
                {
                    "sprite_id": f"0x{fp.sprite_id:02X}",
                    "name": fp.name,
                    "kind": fp.kind,
                    "vram": format_slot_rows(fp.slot_rows),
                }
                for fp in fps
            ],
            "collisions": len(cols),
            "exempted": len(excs),
        })

    # 2. Audit OW areas across phases 0/1/2
    for area_id in sorted(target_ow_areas):
        for phase in range(3):
            sheets, placed = read_ow_area_sprites(rom, area_id, phase)
            fps = resolve_scene_footprints("ow", area_id, phase, sheets, placed, specs)
            cols, excs = detect_scene_collisions("ow", area_id, phase, sheets, fps, exceptions=exceptions)
            collisions.extend(cols)
            exempted.extend(excs)
            scenes_audited.append({
                "scope": "ow",
                "context_id": f"0x{area_id:02X}",
                "phase": phase,
                "loaded_sheets": [f"0x{s:02X}" for s in sheets],
                "placed_sprites": [f"0x{s[0]:02X}" for s in placed],
                "footprints": [
                    {
                        "sprite_id": f"0x{fp.sprite_id:02X}",
                        "name": fp.name,
                        "kind": fp.kind,
                        "vram": format_slot_rows(fp.slot_rows),
                    }
                    for fp in fps
                ],
                "collisions": len(cols),
                "exempted": len(excs),
            })

    return {
        "ok": len(collisions) == 0,
        "summary": {
            "indoor_rooms_checked": len([s for s in scenes_audited if s["scope"] == "dungeon"]),
            "ow_area_phases_checked": len([s for s in scenes_audited if s["scope"] == "ow"]),
            "collision_count": len(collisions),
            "exempted_count": len(exempted),
        },
        "collisions": collisions,
        "exempted": exempted,
        "scenes": scenes_audited,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Static Sprite-VRAM Collision Audit for indoor rooms and overworld areas."
    )
    parser.add_argument("--rom", required=True, type=Path, help="Path to SNES ROM (read-only)")
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Path to Oracle of Secrets repo root containing Sprites/ ASM files",
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    parser.add_argument("--out-json", type=Path, help="Optional path to write JSON report")
    parser.add_argument("--verbose", action="store_true", help="Print per-scene footprints and exempted notes")
    args = parser.parse_args(argv)

    if not args.rom.exists():
        print(f"[FAIL] ROM not found: {args.rom}", file=sys.stderr)
        return 2

    try:
        rom_bytes = args.rom.read_bytes()
        report = audit_sprite_vram_collisions(rom_bytes, root=args.root)
    except Exception as exc:
        print(f"[FAIL] Sprite-VRAM audit parse error: {exc}", file=sys.stderr)
        return 2

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        s = report["summary"]
        status = "PASS" if report["ok"] else "FAIL"
        print(
            f"[{status}] Sprite-VRAM collision audit: "
            f"{s['indoor_rooms_checked']} indoor rooms, "
            f"{s['ow_area_phases_checked']} OW area-phases, "
            f"{s['collision_count']} collisions, "
            f"{s['exempted_count']} documented exceptions"
        )
        if args.verbose:
            for sc in report["scenes"]:
                if not sc["footprints"]:
                    continue
                tag = f"Room {sc['context_id']}" if sc["scope"] == "dungeon" else f"OW {sc['context_id']} ph{sc['phase']}"
                fp_str = ", ".join(f"{f['name']}({f['sprite_id']}): {f['vram']}" for f in sc["footprints"])
                print(f"  {tag}: {fp_str}")
        if report["exempted"] and (args.verbose or not report["ok"]):
            for ex in report["exempted"]:
                loc = (
                    f"Room {ex['context_id']}"
                    if ex["scope"] == "dungeon"
                    else f"OW {ex['context_id']} ph{ex['phase']}"
                )
                print(
                    f"  [EXEMPT] {loc} Slot {ex['slot']} ({','.join(ex['overlap_vram'])}): "
                    f"{ex['writer']['name']} ({ex['writer']['sprite_id']}) vs "
                    f"{ex['victim']['name']} ({ex['victim']['sprite_id']}) — {ex['exception_reason']}"
                )
        for col in report["collisions"]:
            loc = (
                f"Room {col['context_id']}"
                if col["scope"] == "dungeon"
                else f"OW {col['context_id']} ph{col['phase']}"
            )
            print(
                f"  [COLLISION] {loc} Slot {col['slot']} rows {col['overlap_rows']} "
                f"({','.join(col['overlap_vram'])}): "
                f"{col['writer']['name']} ({col['writer']['sprite_id']}) "
                f"[{col['writer']['footprint']}] clobbers "
                f"{col['victim']['name']} ({col['victim']['sprite_id']}) "
                f"[{col['victim']['footprint']}]",
                file=sys.stderr,
            )

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
