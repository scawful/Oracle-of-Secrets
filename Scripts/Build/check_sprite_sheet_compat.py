#!/usr/bin/env python3
"""Overworld (192-map, 3-phase) + Dungeon (296/320-room) Sprite-Sheet, Sprite-Palette,
Water-Enemy Terrain, and Runtime VRAM Compatibility Auditor.

Decodes:
  - All 192 overworld maps ($00-$BF, phases 0/1/2) including rev5 OOSOW192 tail maps ($A0-$BF)
  - Dungeon rooms advertised by legacy, OOSR v1, and split-table OOSR v2 layouts
  - Loaded 4-sheet SpriteBlockset ($00DB57 -> global sheet = byte + $73) and sprite palette IDs
  - OOSG v1 per-world ($DF-$FE) 3bpp window metadata ($0FFED0 + Data/graphics/source_sprite_sheets.json)
  - ASM-derived runtime VRAM / sheet overrides (GirlMaku, KydrogAmbush, EonOwl_ArrivalSheet,
    Wolfos_ApplyGraphics, ApplyKorokSpriteSheets, NMI Slot 1/2/3 streamers, boss DMAs)

Checks:
  1. sprite_palette_oob        : OW sprite palette >= $14 (past 20-entry $0ED580 table)
  2. sprite_sheet_invalid_fmt  : SpriteBlockset loads 2bpp ($71-$72, $DA-$DE), 3bpp BG sheet ($DF-$FE),
                                 or world-restricted $DF-$FE sprite sheet in the wrong world
  3. sprite_sheet_mismatch     : Placed sprite's required OAM slot/sheets missing from active spriteset
  4. sprite_unmapped           : Placed non-overlord sprite missing an explicit rule (no silent pass)
  5. runtime_vram_collision    : Mid-scene VRAM / sheet overwrite colliding with co-present sprites
  6. water_enemy_on_dry_land   : Water-only enemy placed on non-water OverworldTileTypes
  7. phase_palette_parity      : Advisory warning for day/night/peacetime palette drift
  8. weather_swap_unbacked     : Overworld/weather_dynamic.asm Weather_SpriteSwapTable entry whose
                                 req_sheet cannot back dst, or an OW area x phase (TEMPERATE/COASTAL
                                 biome, src placed, req_sheet loaded) where dst's sheet rule fails;
                                 also unknown sprites and malformed/unterminated tables

Usage:
  python3 Scripts/Build/check_sprite_sheet_compat.py --rom <rom.sfc> [--out-json <p>] [--out-md <p>] [--strict]
  python3 Scripts/Build/check_sprite_sheet_compat.py --rom <rom.sfc> --baseline Tests/baselines/sprite_sheet/baseline.json
  python3 Scripts/Build/check_sprite_sheet_compat.py --rom <rom.sfc> --write-baseline Tests/baselines/sprite_sheet/baseline.json
  python3 Scripts/Build/check_sprite_sheet_compat.py --check-registry [--strict]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))

import check_tile16_pins as ctp  # noqa: E402
from check_overworld_seams import effective_tile8_type  # noqa: E402
import scene_intent_common as sic  # noqa: E402
from dungeon_room_layout import LEGACY_ROOM_COUNT, METADATA_PC, V2_BASE, RoomLayout, lorom_span

SPRITE_BLOCKSET_PC = 0x005B57  # $00:DB57 (4 bytes per spriteset; global = byte + $73 if nonzero)
OW_SPR_GFX_PC = 0x007A41       # LW ph0 (+0), LW ph1 (+$40), LW ph2 (+$80), DW (+$80)
OW_SPR_PAL_PC = 0x007B41
SW_SPR_GFX_PC = 0x0166E1       # $02:E6E1 ($80-$9F, 32B)
SW_SPR_PAL_PC = 0x016701       # $02:E701 ($80-$9F, 32B)
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)
ROOMS_SPRITE_PTR_PC = 0x04C298  # Operand of LDA.w RoomData_SpritePointers,Y at $09:C297
OOSR_META_PC = METADATA_PC        # Expanded rooms metadata ($0F:FE80)
OOSG_META_PC = 0x07FED0        # OOSG v1 per-world $DF-$FE window metadata ($0F:FED0)

MAX_VALID_OW_SPR_PAL = 0x14    # $0ED580 table has 20 entries ($00-$13)
MAX_VALID_SPRITE_BLOCKSET = 0x90  # $00DB57 has 144 entries ($00-$8F)
INVALID_2BPP_SHEETS = {0x71, 0x72, 0xDA, 0xDB, 0xDC, 0xDD, 0xDE}
# Custom 3bpp sprite sheets allocated in extended range ($DF-$FE)
# via Data/graphics/source_sprite_sheets.json.
# World IDs follow OOSG v1: 0=LightWorld, 1=DarkWorld, 2=SpecialWorld, 3=Dungeon.
CUSTOM_3BPP_SPRITE_SOURCE_PREFIXES = ("d4_zora/", "sprites/", "editable/")
DEFAULT_CUSTOM_3BPP_SPRITE_WORLDS: dict[int, set[int]] = {
    0xDF: {3},
    0xE0: {3},
    0xE1: {3},
    0xE2: {3},
    0xE7: {2, 3},
    0xF7: {2, 3},
    0xF8: {2, 3},
    0xFA: {0, 1, 3},
    0xFB: {1, 3},
}
DEFAULT_CUSTOM_3BPP_SPRITE_SHEETS = set(DEFAULT_CUSTOM_3BPP_SPRITE_WORLDS)
DEFAULT_CUSTOM_3BPP_SPRITE_SHEETS_BY_WORLD: dict[int, set[int]] = {
    w: {sid for sid, ws in DEFAULT_CUSTOM_3BPP_SPRITE_WORLDS.items() if w in ws}
    for w in range(4)
}
WATER_TILE_TYPES = {0x08, 0x09, 0x0C, 0x0D, 0x0E, 0x0F, 0x4A, *range(0x68, 0x70), 0x80}
# Abyss underwater overworld areas ($70-$75, $78-$7D; Masks/mermaid_form.asm:19-30,
# Overworld/mermaids_cave_music.asm:30-36). All-floor (0x00) tiles on these maps
# are submerged seabed rather than dry land.
ABYSS_UNDERWATER_OW_MAPS: frozenset[int] = frozenset({*range(0x70, 0x76), *range(0x78, 0x7E)})

# Water-only enemies (error if placed on non-water tile) & coastal enemies (warn)
WATER_ONLY_SPRITES: dict[int, str] = {
    0x55: "FireBallZora",
    0x56: "WalkingZora",
    0x81: "WaterBug_Hover",
    0x82: "FourBubbles",
    0xAB: "CheepCheep_Blooper",
}
COASTAL_WATER_SPRITES: dict[int, str] = {
    0xAE: "SeaUrchin",
}

# Light World areas that switch to phase-0 peacetime sprite lists once their
# governing dungeon crystal is obtained (LoadPeacetimeSprites in Overworld/time_system.asm).
PEACETIME_OW_MAPS = {0x1E, 0x2E, 0x2F}

SPRITE_REQUIREMENTS_SCHEMA = "oracle.sprite_requirements.v1"
SPRITE_BASELINE_SCHEMA = "oracle.sprite_sheet_baseline.v1"
SPRITE_REGISTRY_CONSISTENCY_SCHEMA = "oracle.sprite_registry_consistency.v1"
DEFAULT_SPRITE_REQUIREMENTS_PATH = ROOT / "Data" / "qa" / "sprite_requirements.json"
DEFAULT_SPRITE_REGISTRY_CSV_PATH = ROOT / "Sprites" / "registry.csv"

_REQUIRED_SPRITE_ENTRY_KEYS = frozenset({
    "id",
    "name",
    "slot",
    "allowed_sheets",
    "alt_slot",
    "scope",
    "overrides",
    "palette_row",
    "oam_tiles_max",
})
_VALID_SPRITE_KINDS = frozenset({"static_sheet", "page0", "dynamic_vram"})
_VALID_SPRITE_SCOPES = frozenset({"both", "ow", "dungeon"})
_VALID_OVERRIDE_WHEN_KEYS = frozenset({
    "scope",
    "context_ids",
    "context_min",
    "context_max",
    "phases",
    "spr_gfx",
    "loaded_slot_not_in",
    "contract_area",
    "contract_area_set",
})
_VALID_CONTRACT_AREAS = frozenset({"girl_maku_area"})
_VALID_CONTRACT_AREA_SETS = frozenset({"sea_zora_cast_ow_areas"})


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_hex_int(value: Any, field_name: str, *, lo: int = 0, hi: int = 0xFFFF) -> int:
    if _is_strict_int(value):
        num = int(value)
    elif isinstance(value, str):
        s = value.strip()
        if s.startswith(("0x", "0X")):
            try:
                num = int(s, 16)
            except ValueError as exc:
                raise ValueError(f"{field_name}: invalid hex literal {value!r}") from exc
        elif s.startswith("$"):
            try:
                num = int(s[1:], 16)
            except ValueError as exc:
                raise ValueError(f"{field_name}: invalid hex literal {value!r}") from exc
        else:
            raise ValueError(f"{field_name}: expected '0x..' hex string or int, got {value!r}")
    else:
        raise ValueError(f"{field_name}: expected '0x..' hex string or int, got {type(value).__name__}")
    if not (lo <= num <= hi):
        raise ValueError(f"{field_name}: value 0x{num:X} outside [0x{lo:X}, 0x{hi:X}]")
    return num


def _parse_sheet_set(values: Any, field_name: str, *, allow_empty: bool = False) -> set[int]:
    if not isinstance(values, list):
        raise ValueError(f"{field_name}: expected list of sheet IDs")
    if not values and not allow_empty:
        raise ValueError(f"{field_name}: must not be empty")
    return {_parse_hex_int(v, field_name, lo=0x00, hi=0xFF) for v in values}


def _parse_alt_slot(raw_alt: Any, field_name: str) -> tuple[int, set[int]] | None:
    if raw_alt is None:
        return None
    if not isinstance(raw_alt, dict):
        raise ValueError(f"{field_name}: expected object or null")
    slot = raw_alt.get("slot")
    if not _is_strict_int(slot) or not (0 <= slot <= 3):
        raise ValueError(f"{field_name}.slot: expected int 0..3, got {slot!r}")
    sheets = _parse_sheet_set(raw_alt.get("allowed_sheets"), f"{field_name}.allowed_sheets")
    return (int(slot), sheets)


def _validate_and_compile_dynamic_vram(dv: Any, name: str, ctx: str) -> dict[str, Any]:
    if not isinstance(dv, dict):
        raise ValueError(f"{ctx}: expected object")
    for skey in ("reads_slots", "vram_slots"):
        vals = dv.get(skey)
        if not isinstance(vals, list) or not all(_is_strict_int(x) and 0 <= x <= 3 for x in vals):
            raise ValueError(f"{ctx}.{skey}: expected list of ints 0..3")
    drec: dict[str, Any] = {
        "name": name,
        "reads_slots": {int(x) for x in dv["reads_slots"]},
        "vram_slots": {int(x) for x in dv["vram_slots"]},
    }
    if "full_slots" in dv:
        fvals = dv["full_slots"]
        if not isinstance(fvals, list) or not all(_is_strict_int(x) and 0 <= x <= 3 for x in fvals):
            raise ValueError(f"{ctx}.full_slots: expected list of ints 0..3")
        drec["full_slots"] = {int(x) for x in fvals}
    if "tiles" in dv:
        drec["tiles"] = _parse_sheet_set(dv["tiles"], f"{ctx}.tiles", allow_empty=False)
    if "boss_dma" in dv:
        if not isinstance(dv["boss_dma"], bool):
            raise ValueError(f"{ctx}.boss_dma: expected bool")
        drec["boss_dma"] = bool(dv["boss_dma"])
    return drec


def _validate_and_compile_override(
    ov: Any, ctx: str, *, default_name: str | None = None
) -> dict[str, Any]:
    if not isinstance(ov, dict):
        raise ValueError(f"{ctx}: override must be an object")
    raw_when = ov.get("when")
    if not isinstance(raw_when, dict) or not raw_when:
        raise ValueError(f"{ctx}.when: must be a non-empty object")
    unknown = set(raw_when) - _VALID_OVERRIDE_WHEN_KEYS
    if unknown:
        raise ValueError(f"{ctx}.when: unknown predicate keys {sorted(unknown)}")

    compiled_when: dict[str, Any] = {}
    if "scope" in raw_when:
        sc = raw_when["scope"]
        if sc not in ("ow", "dungeon"):
            raise ValueError(f"{ctx}.when.scope: expected 'ow' or 'dungeon', got {sc!r}")
        compiled_when["scope"] = sc
    if "context_ids" in raw_when:
        cids = raw_when["context_ids"]
        if not isinstance(cids, list) or not cids:
            raise ValueError(f"{ctx}.when.context_ids: expected non-empty list")
        compiled_when["context_ids"] = frozenset(
            _parse_hex_int(x, f"{ctx}.when.context_ids", lo=0, hi=0xFFFF) for x in cids
        )
    if "context_min" in raw_when:
        compiled_when["context_min"] = _parse_hex_int(
            raw_when["context_min"], f"{ctx}.when.context_min", lo=0, hi=0xFFFF
        )
    if "context_max" in raw_when:
        compiled_when["context_max"] = _parse_hex_int(
            raw_when["context_max"], f"{ctx}.when.context_max", lo=0, hi=0xFFFF
        )
    if "context_min" in compiled_when and "context_max" in compiled_when:
        if compiled_when["context_min"] > compiled_when["context_max"]:
            raise ValueError(f"{ctx}.when: context_min > context_max")
    if "phases" in raw_when:
        phs = raw_when["phases"]
        if not isinstance(phs, list) or not phs or not all(_is_strict_int(p) and 0 <= p <= 2 for p in phs):
            raise ValueError(f"{ctx}.when.phases: expected non-empty list of ints 0..2")
        compiled_when["phases"] = frozenset(int(p) for p in phs)
    if "spr_gfx" in raw_when:
        sgs = raw_when["spr_gfx"]
        if not isinstance(sgs, list) or not sgs:
            raise ValueError(f"{ctx}.when.spr_gfx: expected non-empty list")
        compiled_when["spr_gfx"] = frozenset(
            _parse_hex_int(x, f"{ctx}.when.spr_gfx", lo=0, hi=0xFF) for x in sgs
        )
    if "loaded_slot_not_in" in raw_when:
        lsn = raw_when["loaded_slot_not_in"]
        if not isinstance(lsn, dict):
            raise ValueError(f"{ctx}.when.loaded_slot_not_in: expected object")
        lslot = lsn.get("slot")
        if not _is_strict_int(lslot) or not (0 <= lslot <= 3):
            raise ValueError(f"{ctx}.when.loaded_slot_not_in.slot: expected int 0..3")
        lsheets = _parse_sheet_set(lsn.get("sheets"), f"{ctx}.when.loaded_slot_not_in.sheets")
        compiled_when["loaded_slot_not_in"] = (int(lslot), frozenset(lsheets))
    if "contract_area" in raw_when:
        ca = raw_when["contract_area"]
        if ca not in _VALID_CONTRACT_AREAS:
            raise ValueError(f"{ctx}.when.contract_area: unsupported contract key {ca!r}")
        compiled_when["contract_area"] = ca
    if "contract_area_set" in raw_when:
        cas = raw_when["contract_area_set"]
        if cas not in _VALID_CONTRACT_AREA_SETS:
            raise ValueError(f"{ctx}.when.contract_area_set: unsupported contract key {cas!r}")
        compiled_when["contract_area_set"] = cas

    has_exempt = ov.get("exempt") is True
    has_dynamic_vram = "dynamic_vram" in ov and ov["dynamic_vram"] is not None
    if has_dynamic_vram:
        raw_name = ov.get("name", default_name)
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValueError(f"{ctx}.name: expected non-empty string")
        drec = _validate_and_compile_dynamic_vram(
            ov["dynamic_vram"], raw_name, f"{ctx}.dynamic_vram"
        )
        return {
            "when": compiled_when,
            "exempt": has_exempt,
            "dynamic_vram": drec,
        }
    if has_exempt:
        return {"when": compiled_when, "exempt": True}

    name = ov.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{ctx}.name: expected non-empty string")
    slot = ov.get("slot")
    if not _is_strict_int(slot) or not (0 <= slot <= 3):
        raise ValueError(f"{ctx}.slot: expected int 0..3, got {slot!r}")
    sheets = _parse_sheet_set(ov.get("allowed_sheets"), f"{ctx}.allowed_sheets")
    alt = _parse_alt_slot(ov.get("alt_slot"), f"{ctx}.alt_slot")
    return {
        "when": compiled_when,
        "exempt": False,
        "name": name,
        "slot": int(slot),
        "sheets": sheets,
        "alt_slot": alt,
    }


def validate_sprite_requirements_doc(doc: Any) -> dict[str, Any]:
    """Validate an oracle.sprite_requirements.v1 JSON document and return it."""
    if not isinstance(doc, dict):
        raise ValueError("sprite requirements document must be a JSON object")
    if doc.get("schema") != SPRITE_REQUIREMENTS_SCHEMA:
        raise ValueError(
            f"sprite requirements schema mismatch: expected {SPRITE_REQUIREMENTS_SCHEMA!r}, "
            f"got {doc.get('schema')!r}"
        )
    sprites = doc.get("sprites")
    if not isinstance(sprites, list) or not sprites:
        raise ValueError("sprite requirements 'sprites' must be a non-empty list")

    seen_ids: set[int] = set()
    for idx, entry in enumerate(sprites):
        ctx = f"sprites[{idx}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{ctx}: must be an object")
        missing = _REQUIRED_SPRITE_ENTRY_KEYS - set(entry.keys())
        if missing:
            raise ValueError(f"{ctx}: missing required keys {sorted(missing)}")

        sid = _parse_hex_int(entry["id"], f"{ctx}.id", lo=0x00, hi=0xF2)
        if sid in seen_ids:
            raise ValueError(f"{ctx}.id: duplicate sprite ID 0x{sid:02X}")
        seen_ids.add(sid)

        name = entry["name"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{ctx}.name: expected non-empty string")

        kind = entry.get("kind", "static_sheet")
        if kind not in _VALID_SPRITE_KINDS:
            raise ValueError(f"{ctx}.kind: invalid kind {kind!r}")

        scope = entry["scope"]
        if scope not in _VALID_SPRITE_SCOPES:
            raise ValueError(f"{ctx}.scope: invalid scope {scope!r}")

        slot = entry["slot"]
        allowed_sheets = entry["allowed_sheets"]
        alt_slot = entry["alt_slot"]
        if kind == "static_sheet":
            if not _is_strict_int(slot) or not (0 <= slot <= 3):
                raise ValueError(f"{ctx}.slot: static_sheet requires int 0..3, got {slot!r}")
            _parse_sheet_set(allowed_sheets, f"{ctx}.allowed_sheets", allow_empty=False)
            _parse_alt_slot(alt_slot, f"{ctx}.alt_slot")
        else:
            if slot is not None:
                raise ValueError(f"{ctx}.slot: {kind} entry must have slot=null")
            if allowed_sheets != []:
                raise ValueError(f"{ctx}.allowed_sheets: {kind} entry must have allowed_sheets=[]")
            if alt_slot is not None:
                raise ValueError(f"{ctx}.alt_slot: {kind} entry must have alt_slot=null")

        overrides = entry["overrides"]
        if not isinstance(overrides, list):
            raise ValueError(f"{ctx}.overrides: expected list")
        for oidx, ov in enumerate(overrides):
            _validate_and_compile_override(
                ov, f"{ctx}.overrides[{oidx}]", default_name=str(name)
            )

        pal_row = entry["palette_row"]
        if pal_row is not None and (not _is_strict_int(pal_row) or not (0 <= pal_row <= 7)):
            raise ValueError(f"{ctx}.palette_row: expected null or int 0..7, got {pal_row!r}")

        oam_max = entry["oam_tiles_max"]
        if oam_max is not None and (not _is_strict_int(oam_max) or not (1 <= oam_max <= 128)):
            raise ValueError(f"{ctx}.oam_tiles_max: expected null or int 1..128, got {oam_max!r}")

        if kind == "dynamic_vram":
            _validate_and_compile_dynamic_vram(
                entry.get("dynamic_vram"), str(name), f"{ctx}.dynamic_vram"
            )

        if "shadowed_static_rule" in entry and entry["shadowed_static_rule"] is not None:
            sr = entry["shadowed_static_rule"]
            if not isinstance(sr, dict):
                raise ValueError(f"{ctx}.shadowed_static_rule: expected object")
            if not isinstance(sr.get("name"), str) or not sr["name"].strip():
                raise ValueError(f"{ctx}.shadowed_static_rule.name: expected non-empty string")
            if not _is_strict_int(sr.get("slot")) or not (0 <= sr["slot"] <= 3):
                raise ValueError(f"{ctx}.shadowed_static_rule.slot: expected int 0..3")
            _parse_sheet_set(sr.get("allowed_sheets"), f"{ctx}.shadowed_static_rule.allowed_sheets")
            _parse_alt_slot(sr.get("alt_slot"), f"{ctx}.shadowed_static_rule.alt_slot")
            if sr.get("scope") not in _VALID_SPRITE_SCOPES:
                raise ValueError(f"{ctx}.shadowed_static_rule.scope: invalid scope")

        if "specific_tiles" in entry and entry["specific_tiles"] is not None:
            st_list = entry["specific_tiles"]
            if not isinstance(st_list, list):
                raise ValueError(f"{ctx}.specific_tiles: expected list")
            for sidx, st_obj in enumerate(st_list):
                if not isinstance(st_obj, dict):
                    raise ValueError(f"{ctx}.specific_tiles[{sidx}]: expected object")
                st_slot = st_obj.get("slot")
                if not _is_strict_int(st_slot) or not (0 <= st_slot <= 3):
                    raise ValueError(f"{ctx}.specific_tiles[{sidx}].slot: expected int 0..3")
                _parse_sheet_set(st_obj.get("tiles"), f"{ctx}.specific_tiles[{sidx}].tiles")

    return doc


def load_sprite_requirements(path: Path | None = None) -> dict[str, Any]:
    """Load and validate Data/qa/sprite_requirements.json."""
    target = path if path is not None else DEFAULT_SPRITE_REQUIREMENTS_PATH
    doc = json.loads(target.read_text(encoding="utf-8"))
    return validate_sprite_requirements_doc(doc)


def _compile_static_rule_dict(raw: dict[str, Any], ctx: str) -> dict[str, Any]:
    rule: dict[str, Any] = {
        "name": str(raw["name"]),
        "slot": int(raw["slot"]),
        "sheets": _parse_sheet_set(raw["allowed_sheets"], f"{ctx}.allowed_sheets"),
        "scope": str(raw["scope"]),
    }
    alt = _parse_alt_slot(raw.get("alt_slot"), f"{ctx}.alt_slot")
    if alt is not None:
        rule["alt_slot"] = alt
    return rule


def build_runtime_tables(doc: dict[str, Any]) -> dict[str, Any]:
    """Compile validated sprite_requirements.json into checker runtime lookup tables."""
    validate_sprite_requirements_doc(doc)
    by_id: dict[int, dict[str, Any]] = {}
    page0: dict[int, str] = {}
    dynamic_vram: dict[int, dict[str, Any]] = {}
    sheet_rules: dict[int, dict[str, Any]] = {}
    overrides: dict[int, list[dict[str, Any]]] = {}
    specific_tiles: dict[tuple[int, int], set[int]] = {}

    for idx, entry in enumerate(doc["sprites"]):
        ctx = f"sprites[{idx}]"
        sid = _parse_hex_int(entry["id"], f"{ctx}.id", lo=0x00, hi=0xF2)
        by_id[sid] = entry
        kind = entry.get("kind", "static_sheet")

        if kind == "page0":
            page0[sid] = str(entry["name"])
            if entry.get("shadowed_static_rule"):
                sheet_rules[sid] = _compile_static_rule_dict(
                    entry["shadowed_static_rule"], f"{ctx}.shadowed_static_rule"
                )
        elif kind == "dynamic_vram":
            dynamic_vram[sid] = _validate_and_compile_dynamic_vram(
                entry["dynamic_vram"], str(entry["name"]), f"{ctx}.dynamic_vram"
            )
            if entry.get("shadowed_static_rule"):
                sheet_rules[sid] = _compile_static_rule_dict(
                    entry["shadowed_static_rule"], f"{ctx}.shadowed_static_rule"
                )
        else:
            sheet_rules[sid] = _compile_static_rule_dict(entry, ctx)

        if entry["overrides"]:
            overrides[sid] = [
                _validate_and_compile_override(
                    ov, f"{ctx}.overrides[{oidx}]", default_name=str(entry["name"])
                )
                for oidx, ov in enumerate(entry["overrides"])
            ]

        for st_obj in entry.get("specific_tiles", []) or []:
            specific_tiles[(sid, int(st_obj["slot"]))] = _parse_sheet_set(
                st_obj["tiles"], f"{ctx}.specific_tiles.tiles"
            )

    return {
        "by_id": by_id,
        "page0": page0,
        "dynamic_vram": dynamic_vram,
        "sheet_rules": sheet_rules,
        "overrides": overrides,
        "specific_tiles": specific_tiles,
    }


# Shared tables populated from Data/qa/sprite_requirements.json at module import time.
# Legacy in-memory SPRITE_SHEET_RULES entry shape preserved for callers:
#   0xB2: {"name": "WindmillGuy", "slot": 3, "sheets": {0xAB}, "scope": "dungeon"}
SPRITE_REQUIREMENTS_DOC: dict[str, Any] = {}
SPRITE_REQUIREMENTS_BY_ID: dict[int, dict[str, Any]] = {}
PAGE0_INDEPENDENT_SPRITES: dict[int, str] = {}
DYNAMIC_VRAM_SPRITES: dict[int, dict[str, Any]] = {}
SPRITE_SHEET_RULES: dict[int, dict[str, Any]] = {}
SPRITE_OVERRIDES: dict[int, list[dict[str, Any]]] = {}
SPRITE_SPECIFIC_TILES: dict[tuple[int, int], set[int]] = {}


def apply_sprite_requirements(doc: dict[str, Any]) -> None:
    """Populate module-level sprite requirement tables in-place from a validated doc."""
    compiled = build_runtime_tables(doc)
    SPRITE_REQUIREMENTS_DOC.clear()
    SPRITE_REQUIREMENTS_DOC.update(doc)
    SPRITE_REQUIREMENTS_BY_ID.clear()
    SPRITE_REQUIREMENTS_BY_ID.update(compiled["by_id"])
    PAGE0_INDEPENDENT_SPRITES.clear()
    PAGE0_INDEPENDENT_SPRITES.update(compiled["page0"])
    DYNAMIC_VRAM_SPRITES.clear()
    DYNAMIC_VRAM_SPRITES.update(compiled["dynamic_vram"])
    SPRITE_SHEET_RULES.clear()
    SPRITE_SHEET_RULES.update(compiled["sheet_rules"])
    SPRITE_OVERRIDES.clear()
    SPRITE_OVERRIDES.update(compiled["overrides"])
    SPRITE_SPECIFIC_TILES.clear()
    SPRITE_SPECIFIC_TILES.update(compiled["specific_tiles"])


apply_sprite_requirements(load_sprite_requirements())


def load_custom_3bpp_sprite_sheets_by_world(root: Path = ROOT) -> dict[int, set[int]]:
    """Load OOSG per-world ($DF-$FE) custom 3bpp sprite sheet IDs from source_sprite_sheets.json."""
    by_world: dict[int, set[int]] = {
        w: set(s) for w, s in DEFAULT_CUSTOM_3BPP_SPRITE_SHEETS_BY_WORLD.items()
    }
    manifest = root / "Data" / "graphics" / "source_sprite_sheets.json"
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            parsed: dict[int, set[int]] = {0: set(), 1: set(), 2: set(), 3: set()}
            for entry in data.get("sheets", []):
                g = entry.get("global_sheet")
                src = entry.get("source", "")
                if not g or not src.startswith(CUSTOM_3BPP_SPRITE_SOURCE_PREFIXES):
                    continue
                gid = int(str(g), 0)
                worlds = entry.get("worlds")
                if isinstance(worlds, list) and worlds:
                    for w in worlds:
                        if isinstance(w, int) and w in parsed:
                            parsed[w].add(gid)
                else:
                    for w in parsed:
                        parsed[w].add(gid)
            return parsed
        except Exception:
            pass
    return by_world


def load_custom_3bpp_sprite_sheets(root: Path = ROOT) -> set[int]:
    """Load union of extended ($DF-$FE) custom 3bpp sprite sheet IDs across all worlds."""
    by_world = load_custom_3bpp_sprite_sheets_by_world(root)
    return set().union(*by_world.values())


def load_custom_3bpp_sprite_sheet_worlds(root: Path = ROOT) -> dict[int, set[int]]:
    """Load allowed OOSG v1 world IDs (0=LW, 1=DW, 2=Special, 3=Dungeon) per $DF-$FE sprite sheet."""
    by_world = load_custom_3bpp_sprite_sheets_by_world(root)
    worlds: dict[int, set[int]] = {}
    for w, sids in by_world.items():
        for sid in sids:
            worlds.setdefault(sid, set()).add(w)
    return worlds


def load_custom_sprite_names(root: Path = ROOT) -> dict[int, str]:
    out: dict[int, str] = {}
    csv_path = root / "Sprites" / "registry.csv"
    if not csv_path.exists():
        return out
    with csv_path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                sid = int(row["id"].lstrip("$"), 16)
            except Exception:
                continue
            out.setdefault(sid, row["name"])
    return out


def decode_sprite_blockset(rom: bytes, blockset_id: int) -> list[int]:
    off = SPRITE_BLOCKSET_PC + blockset_id * 4
    if off + 4 > len(rom):
        return [0, 0, 0, 0]
    raw = rom[off:off + 4]
    return [(b + 0x73) if b != 0 else 0 for b in raw]


def _decode_oosg_header(rom: bytes) -> dict[str, Any] | None:
    if len(rom) < OOSG_META_PC + 32 or rom[OOSG_META_PC:OOSG_META_PC + 4] != b"OOSG":
        return None
    version = ctp.read_u16(rom, OOSG_META_PC + 4)
    win_base = rom[OOSG_META_PC + 6]
    win_count = rom[OOSG_META_PC + 7]
    world_count = rom[OOSG_META_PC + 8]
    stride = ctp.read_u16(rom, OOSG_META_PC + 10)
    wb_snes = rom[OOSG_META_PC + 12] | (rom[OOSG_META_PC + 13] << 8) | (rom[OOSG_META_PC + 14] << 16)
    wb_pc = ctp.snes_to_pc(wb_snes) if wb_snes else -1
    if wb_pc < 0 or wb_pc + stride * 3 > len(rom):
        wb_pc = -1
    return {
        "version": version,
        "window_base": win_base,
        "window_count": win_count,
        "world_count": world_count,
        "stride": stride,
        "window_bank_pc": wb_pc,
    }


def _world_id_for_ow(map_id: int) -> int:
    if map_id < 0x40:
        return 0
    if map_id < 0x80:
        return 1
    return 2


def _is_valid_water_terrain(map_id: int, tile_types: list[int]) -> bool:
    """Return True if tile_types support a water/coastal sprite on map_id."""
    if any(t in WATER_TILE_TYPES for t in tile_types):
        return True
    if map_id in ABYSS_UNDERWATER_OW_MAPS:
        return bool(tile_types) and all(t == 0x00 or t in WATER_TILE_TYPES for t in tile_types)
    return False


def _check_sheet_format(
    sheets: list[int],
    custom_spr_sheets: set[int],
    world_id: int | None = None,
    sheet_worlds: dict[int, set[int]] | None = None,
    oosg_info: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    bad: list[dict[str, Any]] = []
    for slot, sid in enumerate(sheets):
        if sid == 0:
            continue
        if sid in INVALID_2BPP_SHEETS:
            bad.append({"slot": slot, "sheet": f"0x{sid:02X}", "reason": "2bpp_font_hud_sheet_in_sprite_slot"})
        elif sid >= 0xDF:
            if sid not in custom_spr_sheets:
                bad.append({"slot": slot, "sheet": f"0x{sid:02X}", "reason": "3bpp_bg_or_unmapped_sheet_in_sprite_slot"})
                continue
            if world_id is not None and sheet_worlds is not None:
                allowed_w = sheet_worlds.get(sid)
                if allowed_w is not None and world_id not in allowed_w:
                    bad.append({
                        "slot": slot,
                        "sheet": f"0x{sid:02X}",
                        "reason": f"3bpp_sheet_wrong_world_{world_id}",
                    })
                    continue
            if oosg_info is not None and world_id is not None and oosg_info["window_bank_pc"] >= 0:
                base = oosg_info["window_base"]
                cnt = oosg_info["window_count"]
                if base <= sid < base + cnt and 0 <= world_id < oosg_info["world_count"]:
                    idx = world_id * cnt + (sid - base)
                    if idx < oosg_info["stride"] and rom_byte_zero(oosg_info, idx):
                        bad.append({
                            "slot": slot,
                            "sheet": f"0x{sid:02X}",
                            "reason": f"oosg_window_unallocated_world_{world_id}",
                        })
    return bad


def rom_byte_zero(oosg_info: dict[str, Any], idx: int) -> bool:
    # Populated dynamically when OOSG window bank bytes are attached.
    bank_bytes = oosg_info.get("bank_bytes")
    if bank_bytes is None or idx >= len(bank_bytes):
        return False
    return bank_bytes[idx] == 0


def _make_mismatch(
    sid: int,
    label: str,
    slot: int,
    allowed: set[int],
    sheets: list[int],
) -> dict[str, Any]:
    return {
        "sprite_id": f"0x{sid:02X}",
        "sprite_name": label,
        "required_slot": slot,
        "loaded_sheet": f"0x{sheets[slot]:02X}",
        "expected_sheets": [f"0x{x:02X}" for x in sorted(allowed)],
        "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
    }


def _match_override_when(
    when: dict[str, Any],
    *,
    scope: str,
    context_id: int,
    phase: int,
    spr_gfx: int,
    sheets: list[int] | None,
    contracts: dict[str, Any] | None,
) -> bool:
    if "scope" in when and scope != when["scope"]:
        return False
    if "context_ids" in when and context_id not in when["context_ids"]:
        return False
    if "context_min" in when and context_id < when["context_min"]:
        return False
    if "context_max" in when and context_id > when["context_max"]:
        return False
    if "phases" in when and phase not in when["phases"]:
        return False
    if "spr_gfx" in when and spr_gfx not in when["spr_gfx"]:
        return False
    if "loaded_slot_not_in" in when:
        chk_slot, disallowed_complement = when["loaded_slot_not_in"]
        if sheets is None or sheets[chk_slot] in disallowed_complement:
            return False
    if "contract_area" in when:
        key = when["contract_area"]
        default_val = 0x5A if key == "girl_maku_area" else -1
        area_val = (contracts or {}).get(key, default_val)
        if context_id != area_val:
            return False
    if "contract_area_set" in when:
        key = when["contract_area_set"]
        if key == "sea_zora_cast_ow_areas":
            area_set = _get_sea_zora_cast_ow_areas(contracts)
        else:
            area_set = set((contracts or {}).get(key, ()))
        if context_id not in area_set:
            return False
    return True


def _resolve_dynamic_vram_override(
    sid: int,
    scope: str,
    context_id: int = -1,
    phase: int = -1,
    spr_gfx: int = -1,
    sheets: list[int] | None = None,
    contracts: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return matching context-scoped dynamic_vram spec from SPRITE_OVERRIDES, or None."""
    for ov in SPRITE_OVERRIDES.get(sid, ()):
        if _match_override_when(
            ov["when"],
            scope=scope,
            context_id=context_id,
            phase=phase,
            spr_gfx=spr_gfx,
            sheets=sheets,
            contracts=contracts,
        ):
            if ov.get("dynamic_vram") is not None:
                return ov["dynamic_vram"]
            return None
    return None


def _resolve_active_dynamic_vram(
    sid: int,
    scope: str,
    context_id: int = -1,
    phase: int = -1,
    spr_gfx: int = -1,
    sheets: list[int] | None = None,
    contracts: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return active dynamic_vram spec for sid in this context, honoring exempt overrides."""
    for ov in SPRITE_OVERRIDES.get(sid, ()):
        if _match_override_when(
            ov["when"],
            scope=scope,
            context_id=context_id,
            phase=phase,
            spr_gfx=spr_gfx,
            sheets=sheets,
            contracts=contracts,
        ):
            if ov.get("dynamic_vram") is not None:
                return ov["dynamic_vram"]
            return None
    return DYNAMIC_VRAM_SPRITES.get(sid)


def _resolve_sprite_requirement(
    sid: int,
    scope: str,
    context_id: int = -1,
    phase: int = -1,
    spr_gfx: int = -1,
    sheets: list[int] | None = None,
    contracts: dict[str, Any] | None = None,
) -> tuple[str, int, set[int], tuple[int, set[int]] | None] | None:
    """Return (label, primary_slot, allowed_sheets, alt_slot) or None if Page-0/dynamic."""
    if sid in PAGE0_INDEPENDENT_SPRITES:
        return None
    if sid in DYNAMIC_VRAM_SPRITES:
        return None

    rule = SPRITE_SHEET_RULES.get(sid)
    if rule is None:
        return ("UNMAPPED", -1, set(), None)

    for ov in SPRITE_OVERRIDES.get(sid, ()):
        if _match_override_when(
            ov["when"],
            scope=scope,
            context_id=context_id,
            phase=phase,
            spr_gfx=spr_gfx,
            sheets=sheets,
            contracts=contracts,
        ):
            if ov.get("exempt") or ov.get("dynamic_vram") is not None:
                return None
            alt = ov.get("alt_slot")
            if alt is not None:
                alt = (alt[0], set(alt[1]))
            return (ov["name"], ov["slot"], set(ov["sheets"]), alt)

    if rule["scope"] != "both" and rule["scope"] != scope:
        # Cross-scope fallback still enforces the same OAM slot contract if placed there.
        pass
    return (rule["name"], rule["slot"], rule["sheets"], rule.get("alt_slot"))


def _check_sprite_rule(
    sid: int,
    sheets: list[int],
    scope: str,
    context_id: int = -1,
    phase: int = -1,
    spr_gfx: int = -1,
    *,
    effective_sheets: list[int] | None = None,
    contracts: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    resolved = _resolve_sprite_requirement(sid, scope, context_id, phase, spr_gfx, sheets, contracts)
    if resolved is None:
        return None
    label, slot, allowed, alt = resolved
    if slot < 0:
        return None
    active = effective_sheets if effective_sheets is not None else sheets
    if active[slot] in allowed:
        return None
    if alt is not None:
        alt_slot, alt_allowed = alt
        if active[alt_slot] in alt_allowed:
            return None
    return _make_mismatch(sid, label, slot, allowed, active)


def _sprite_consumed_slots_and_tiles(
    sid: int,
    sheets: list[int],
    scope: str,
    context_id: int,
    phase: int,
    spr_gfx: int,
    contracts: dict[str, Any] | None = None,
) -> list[tuple[str, int, set[int], set[int] | None]]:
    """Return list of (label, slot_idx, allowed_sheets, specific_tiles_or_None) read by sid."""
    if sid in PAGE0_INDEPENDENT_SPRITES or sid in DYNAMIC_VRAM_SPRITES:
        return []
    resolved = _resolve_sprite_requirement(sid, scope, context_id, phase, spr_gfx, sheets, contracts)
    if resolved is None:
        return []
    label, slot, allowed, alt = resolved
    if slot < 0:
        return []
    # Check if alt_slot is currently satisfied in static sheets instead of primary
    if sheets[slot] not in allowed and alt is not None and sheets[alt[0]] in alt[1]:
        return [(label, alt[0], alt[1], _specific_tiles_for_sprite(sid, alt[0], scope, context_id, spr_gfx))]
    tiles = _specific_tiles_for_sprite(sid, slot, scope, context_id, spr_gfx)
    return [(label, slot, allowed, tiles)]


def _specific_tiles_for_sprite(sid: int, slot: int, scope: str, context_id: int, spr_gfx: int) -> set[int] | None:
    """Return exact Page 1 tile numbers for sprites whose OAM table is known, else None (whole slot)."""
    tiles = SPRITE_SPECIFIC_TILES.get((sid, slot))
    return set(tiles) if tiles is not None else None


def _parse_hex_tokens(line: str) -> list[int]:
    return [int(m, 16) for m in re.findall(r"\$([0-9A-Fa-f]{2,4})", line)]


_DEFAULT_SEA_ZORA_CAST_OW_AREAS = frozenset({0xA6})
_CACHED_SEA_ZORA_CAST_OW_AREAS: set[int] | None = None


def _parse_sea_zora_cast_ow_areas(root: Path = ROOT) -> set[int]:
    """Parse active area IDs from SeaZoraCast_OwAreaTable in Sprites/NPCs/sea_zora_cast.asm."""
    szc_path = root / "Sprites" / "NPCs" / "sea_zora_cast.asm"
    if szc_path.exists():
        txt = szc_path.read_text(encoding="utf-8", errors="ignore")
        m_tbl = re.search(
            r"SeaZoraCast_OwAreaTable:(.*?)SeaZoraCast_OwAreaTableEnd:",
            txt,
            re.S,
        )
        if m_tbl:
            areas = {
                int(m.group(1), 16)
                for m in re.finditer(
                    r"db\s+\$([0-9A-Fa-f]{2}),\s*!Sub_SeaZora_",
                    m_tbl.group(1),
                )
            }
            if areas:
                return areas
    return set(_DEFAULT_SEA_ZORA_CAST_OW_AREAS)


def _get_sea_zora_cast_ow_areas(contracts: dict[str, Any] | None = None) -> set[int]:
    global _CACHED_SEA_ZORA_CAST_OW_AREAS
    if contracts is not None and "sea_zora_cast_ow_areas" in contracts:
        return contracts["sea_zora_cast_ow_areas"]
    if _CACHED_SEA_ZORA_CAST_OW_AREAS is None:
        _CACHED_SEA_ZORA_CAST_OW_AREAS = _parse_sea_zora_cast_ow_areas(ROOT)
    return _CACHED_SEA_ZORA_CAST_OW_AREAS


def parse_runtime_vram_contracts(root: Path = ROOT) -> dict[str, Any]:
    """Parse runtime VRAM / sheet override specs directly from ASM files (with safe fallback)."""
    contracts: dict[str, Any] = {
        "girl_maku_area": 0x5A,
        "girl_maku_vram": [0x5000, 0x5200, 0x5C00, 0x5CC0, 0x5D00, 0x5DC0],
        "girl_maku_slots": {0, 1, 2, 3},
        "kydrog_stalfos_slots": [(0, 0xBB), (3, 0x80)],
        # Glade ambush: Kydrog draws from Slot 1 sheet $43 (global $B6) via
        # KydrogBossSheet43_Draw; KydrogAmbush_ClearAnimals removes $59/$5A first.
        "kydrog_ambush_area": 0x80,
        "kydrog_ambush_draw": (1, 0xB6),
        "kydrog_ambush_cleared": {0x59, 0x5A},
        "eon_owl_arrival": {"area": 0x40, "spriteset": 0x18, "slot": 0, "sheet": 0xB5},
        "wolfos_slots": {2, 3},
        "korok_slots": {0, 1, 2},
        "sea_zora_cast_ow_areas": _parse_sea_zora_cast_ow_areas(root),
    }

    sym_path = root / "Core" / "symbols.asm"
    if sym_path.exists():
        m_gm_area = re.search(r"!GirlMakuArea\s*=\s*\$([0-9A-Fa-f]{2})", sym_path.read_text(encoding="utf-8", errors="ignore"))
        if m_gm_area:
            contracts["girl_maku_area"] = int(m_gm_area.group(1), 16)

    gm_path = root / "Overworld" / "girl_maku_gfx.asm"
    if gm_path.exists():
        txt = gm_path.read_text(encoding="utf-8", errors="ignore")
        addrs: list[int] = []
        slots: set[int] = set()
        for m in re.finditer(r"%ApplyGraphicsSpan\([^,]+,\s*\$([0-9A-Fa-f]{4}),\s*\$([0-9A-Fa-f]{4})\)", txt):
            dest = int(m.group(1), 16)
            byte_len = int(m.group(2), 16)
            word_end = dest + (byte_len // 2)
            addrs.append(dest)
            for sl in range(4):
                sl_start, sl_end = 0x5000 + sl * 0x400, 0x5400 + sl * 0x400
                if dest < sl_end and word_end > sl_start:
                    slots.add(sl)
        if addrs:
            contracts["girl_maku_vram"] = addrs
            contracts["girl_maku_slots"] = slots

    ky_path = root / "Sprites" / "Bosses" / "kydrog.asm"
    if ky_path.exists():
        txt = ky_path.read_text(encoding="utf-8", errors="ignore")
        m = re.search(
            r"KydrogAmbush_LoadStalfosArt:.*?db\s+\$([0-9A-Fa-f]{2}),\s*\$([0-9A-Fa-f]{2}).*?db\s+\$([0-9A-Fa-f]{2}),\s*\$([0-9A-Fa-f]{2})",
            txt,
            re.S,
        )
        if m:
            sh0, sh3 = int(m.group(1), 16) + 0x73, int(m.group(2), 16) + 0x73
            v0 = ((int(m.group(3), 16) << 8) - 0x5000) >> 10
            v3 = ((int(m.group(4), 16) << 8) - 0x5000) >> 10
            contracts["kydrog_stalfos_slots"] = [(v0, sh0), (v3, sh3)]
        m_area = re.search(
            r"\$8A\s*:\s*CMP\.b\s+#\$([0-9A-Fa-f]{2})\s*:\s*BNE\s+\.not_glade", txt
        )
        if m_area:
            contracts["kydrog_ambush_area"] = int(m_area.group(1), 16)
        m_draw = re.search(r"^KydrogBossSheet([0-9A-Fa-f]{2})_Draw:", txt, re.M)
        if m_draw:
            raw = int(m_draw.group(1), 16)
            m_slot = re.search(r"Kydrog switches to Slot (\d) \(\$" + m_draw.group(1), txt)
            d_slot = int(m_slot.group(1)) if m_slot else contracts["kydrog_ambush_draw"][0]
            contracts["kydrog_ambush_draw"] = (d_slot, raw + 0x73)
        # Sprites removed before the art swap only count when ClearAnimals runs first.
        cleared: set[int] = set()
        m_clear = re.search(r"^KydrogAmbush_ClearAnimals:\s*\{(.*?)^\}", txt, re.S | re.M)
        i_clear = txt.find("JSR KydrogAmbush_ClearAnimals")
        i_load = txt.find("JSR KydrogAmbush_LoadStalfosArt")
        if m_clear and 0 <= i_clear < i_load:
            cleared = {
                int(x, 16)
                # A comparison that hides a sprite leaves its state active.
                for x in re.findall(
                    r"CMP\.b\s+#\$([0-9A-Fa-f]{2})\s*:\s*"
                    r"(?:BEQ\s+\.clear\b|BNE\s+\.next\s+\.clear\s+STZ\.w\s+SprState)",
                    m_clear.group(1),
                )
            }
        contracts["kydrog_ambush_cleared"] = cleared

    wf_path = root / "Sprites" / "Bosses" / "wolfos.asm"
    if wf_path.exists():
        txt = wf_path.read_text(encoding="utf-8", errors="ignore")
        if "$5800" in txt and "$5FFF" in txt:
            contracts["wolfos_slots"] = {2, 3}

    eo_path = root / "Sprites" / "NPCs" / "eon_owl.asm"
    if eo_path.exists():
        txt = eo_path.read_text(encoding="utf-8", errors="ignore")
        m_ss = re.search(r"EonOwl_ArrivalSheet:.*?\$0AA3\s*:\s*CMP\.b\s+#\$([0-9A-Fa-f]{2}).*?\$8A\s*:\s*CMP\.b\s+#\$([0-9A-Fa-f]{2}).*?LDY\.b\s+#\$([0-9A-Fa-f]{2})", txt, re.S)
        if m_ss:
            contracts["eon_owl_arrival"] = {
                "area": int(m_ss.group(2), 16),
                "spriteset": int(m_ss.group(1), 16),
                "slot": 0,
                "sheet": int(m_ss.group(3), 16) + 0x73,
            }

    return contracts


def _compute_effective_sheets(
    sheets: list[int],
    scope: str,
    context_id: int,
    spr_gfx: int,
    spr_ids: set[int],
    contracts: dict[str, Any],
) -> list[int]:
    """Compute effective Slot 0..3 sheets after non-destructive load-time overrides (e.g. EonOwl_ArrivalSheet)."""
    eff = list(sheets)
    arr = contracts["eon_owl_arrival"]
    if scope == "ow" and context_id == arr["area"] and spr_gfx == arr["spriteset"] and 0x0A in spr_ids:
        eff[arr["slot"]] = arr["sheet"]
    # D6 Goron Mines AntiKirby ($B2) slot-isolated overrides (Core/part00.asm + Dungeons/d3_prison_blade.asm):
    # $00A8 loads $B2 into unused Slot 3; $00A9 loads $B2 into unused Slot 1 (preserving Slot 0 $A2 for Debirando/Leever).
    if scope == "dungeon" and spr_gfx == 0x4A:
        if context_id == 0x00A8 and eff[3] == 0xC5:
            eff[3] = 0xB2
        elif context_id == 0x00A9 and eff[1] == 0x82:
            eff[1] = 0xB2
    # D4 Zora Temple $0131 (Sprites/NPCs/dream_power.asm): Slot 2 ($95 -> $8F) for Rat ($6D) + Keese ($6F)
    # while preserving Slot 0 ($92 BlueBari) and Slot 3 ($C6 CrystalSwitch).
    if scope == "dungeon" and context_id == 0x0131 and spr_gfx == 0x51:
        eff[2] = 0x8F
    return eff


def _detect_runtime_vram_collisions(
    spr_list: list[tuple[int, int, int]],
    sheets: list[int],
    scope: str,
    context_id: int,
    phase: int,
    spr_gfx: int,
    contracts: dict[str, Any],
) -> list[dict[str, Any]]:
    """Detect mid-scene Slot 0..3 VRAM / sheet collisions against co-present sprites."""
    spr_ids = {s[2] for s in spr_list}
    eff_sheets = _compute_effective_sheets(sheets, scope, context_id, spr_gfx, spr_ids, contracts)
    writers: list[dict[str, Any]] = []

    # 1. Overworld !GirlMakuArea ($5A): GirlMaku_BlankedGraphics / GirlMaku_ScrollSprites
    gm_area = contracts.get("girl_maku_area", 0x5A)
    if scope == "ow" and context_id == gm_area:
        writers.append({
            "writer": "GirlMaku_BlankedGraphics/ScrollSprites (Overworld/girl_maku_gfx.asm)",
            "trigger_sprite": "0x9E" if 0x9E in spr_ids else f"area_hook_0x{gm_area:02X}",
            "slots": {sl: None for sl in contracts["girl_maku_slots"]},
            "tiles": None,
            "targets": [f"0x{x:04X}" for x in contracts["girl_maku_vram"]],
            "self_exempt": {0x9E},
        })

    # 2. SW $80 glade ambush (0x7B KydrogNPC): KydrogAmbush_LoadStalfosArt
    if scope == "ow" and 0x7B in spr_ids and context_id == contracts.get("kydrog_ambush_area", 0x80):
        k_slots = {sl: sh for sl, sh in contracts["kydrog_stalfos_slots"]}
        d_slot, d_sheet = contracts.get("kydrog_ambush_draw", (1, 0xB6))
        writers.append({
            "writer": "KydrogAmbush_LoadStalfosArt (Sprites/Bosses/kydrog.asm)",
            "trigger_sprite": "0x7B",
            "slots": k_slots,
            "tiles": None,
            "targets": [f"${0x5000 + sl * 0x400:04X}->0x{sh:02X}" for sl, sh in contracts["kydrog_stalfos_slots"]],
            # KydrogAmbush_ClearAnimals removes these before the swap.
            "self_exempt": set(contracts.get("kydrog_ambush_cleared", set())),
            # During the ambush Kydrog draws from KydrogBossSheet43_Draw, not his Slot 3 NPC art;
            # that sheet must be loaded and must survive the swap.
            "reader_overrides": {0x7B: [("KydrogNPC_AmbushSheet", d_slot, {d_sheet}, None)]},
        })

    # 3. OW $40 ss=$18: EonOwl_ArrivalSheet overrides Slot 0 (0x89 -> 0xB5)
    arr = contracts["eon_owl_arrival"]
    if scope == "ow" and context_id == arr["area"] and spr_gfx == arr["spriteset"] and 0x0A in spr_ids:
        writers.append({
            "writer": "EonOwl_ArrivalSheet (Sprites/NPCs/eon_owl.asm)",
            "trigger_sprite": "0x0A",
            "slots": {arr["slot"]: arr["sheet"]},
            "tiles": None,
            "targets": [f"Slot{arr['slot']}->0x{arr['sheet']:02X}"],
            "self_exempt": {0x0A},
        })

    # 4. Wolfos_ApplyGraphics ($5800..$5FFF Slots 2 & 3)
    if 0xA9 in spr_ids:
        writers.append({
            "writer": "Wolfos_ApplyGraphics (Sprites/Bosses/wolfos.asm)",
            "trigger_sprite": "0xA9",
            "slots": {sl: -1 for sl in contracts["wolfos_slots"]},
            "tiles": None,
            "targets": ["$5800-$5FFF (Slots 2 & 3)"],
            "self_exempt": {0xA9},
        })

    # 5. ApplyKorokSpriteSheets ($5000-$5BFF Slots 0, 1, 2 on OW $81 or 0xF1 Korok)
    if (scope == "ow" and context_id == 0x81) or 0xF1 in spr_ids:
        writers.append({
            "writer": "ApplyKorokSpriteSheets (Overworld/custom_gfx.asm)",
            "trigger_sprite": "0xF1" if 0xF1 in spr_ids else "area_hook_0x81",
            "slots": {sl: -1 for sl in contracts["korok_slots"]},
            "tiles": None,
            "targets": ["$5000-$5BFF (Slots 0..2)"],
            "self_exempt": {0xF1},
        })

    # 5b. SeaZoraCast Slot 1 ($5400-$57FF) NMI uploader on listed OW areas
    if (
        scope == "ow"
        and context_id in _get_sea_zora_cast_ow_areas(contracts)
        and 0xB8 in spr_ids
    ):
        writers.append({
            "writer": "SeaZoraCast_EnsureVram (Sprites/NPCs/sea_zora_cast.asm)",
            "trigger_sprite": "0xB8",
            "slots": {1: -1},
            "tiles": None,
            "targets": ["$5400-$57FF (Slot 1)"],
            "self_exempt": {0xB8},
        })

    # 6. Staged NMI Slot 2/3 tile uploaders co-present with static slot consumers
    for dyn_id in sorted(spr_ids):
        dyn = _resolve_active_dynamic_vram(
            dyn_id, scope, context_id, phase, spr_gfx, eff_sheets, contracts
        )
        if dyn is None:
            continue
        tiles = dyn.get("tiles")
        if not tiles or dyn.get("boss_dma"):
            continue
        writers.append({
            "writer": f"{dyn['name']} NMI VRAM uploader",
            "trigger_sprite": f"0x{dyn_id:02X}",
            "slots": {sl: -1 for sl in dyn["vram_slots"]},
            "tiles": tiles,
            "targets": [f"Slot{sl} tiles({len(tiles)})" for sl in sorted(dyn["vram_slots"])],
            "self_exempt": {dyn_id},
        })

    if not writers:
        return []

    collisions: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, int, int]] = set()
    for w in writers:
        overrides = w.get("reader_overrides", {})
        for _sy, _sx, sid in spr_list:
            if sid in w["self_exempt"]:
                continue
            reads = overrides.get(sid)
            if reads is None:
                reads = _sprite_consumed_slots_and_tiles(
                    sid, eff_sheets, scope, context_id, phase, spr_gfx, contracts
                )
            for v_name, slot, allowed, v_tiles in reads:
                if slot not in w["slots"]:
                    if sid in overrides and eff_sheets[slot] not in allowed:
                        # Scene-specific art the writer's scene needs is not loaded at all.
                        pair_key = (w["writer"], sid, slot)
                        if pair_key not in seen_pairs:
                            seen_pairs.add(pair_key)
                            collisions.append({
                                "writer": w["writer"],
                                "trigger_sprite": w["trigger_sprite"],
                                "vram_targets": w["targets"],
                                "victim_sprite_id": f"0x{sid:02X}",
                                "victim_sprite_name": v_name,
                                "colliding_slot": slot,
                                "overwritten_with": "scene_sheet_not_loaded",
                                "expected_sheets": [f"0x{x:02X}" for x in sorted(allowed)],
                                "all_loaded_sheets": [f"0x{x:02X}" for x in eff_sheets],
                            })
                    continue
                new_sheet = w["slots"][slot]
                # If writer wrote the exact sheet the reader expects (e.g., Squirrel 0x5A Spot 0 0xB5 on OW $40? Wait check!),
                # check if new_sheet satisfies allowed:
                if new_sheet is not None and new_sheet >= 0 and new_sheet in allowed:
                    continue
                # If writer only touches specific NMI tile numbers and victim's OAM tiles are disjoint, safe:
                if w["tiles"] is not None and v_tiles is not None and w["tiles"].isdisjoint(v_tiles):
                    continue
                pair_key = (w["writer"], sid, slot)
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                collisions.append({
                    "writer": w["writer"],
                    "trigger_sprite": w["trigger_sprite"],
                    "vram_targets": w["targets"],
                    "victim_sprite_id": f"0x{sid:02X}",
                    "victim_sprite_name": v_name,
                    **({"overlapping_tiles": [f"0x{t:02X}" for t in sorted(w["tiles"] & v_tiles)]}
                       if w["tiles"] is not None and v_tiles is not None else {}),
                    "colliding_slot": slot,
                    "overwritten_with": (
                        f"0x{new_sheet:02X}"
                        if (new_sheet is not None and new_sheet >= 0)
                        else "custom_vram_dma"
                    ),
                    "expected_sheets": [f"0x{x:02X}" for x in sorted(allowed)],
                    "all_loaded_sheets": [f"0x{x:02X}" for x in eff_sheets],
                })
    return collisions


# --- Weather_SpriteSwapTable (Overworld/weather_dynamic.asm) ---------------------------------
WEATHER_ASM_REL = Path("Overworld") / "weather_dynamic.asm"
WEATHER_SWAP_CLASSES = {1, 2}  # !WB_TEMPERATE, !WB_COASTAL (Weather_IsAmbientRainHere)
WEATHER_SWAP_TIERS = (2, 3)    # Rain, Storm
WEATHER_BIOME_COUNT = 0xC0     # OW $00-$BF


def _asm_db_values(body: str) -> list[int] | None:
    """Parse one `db a, b, ...` operand list ($hex or decimal). None if any token is not a byte."""
    vals: list[int] = []
    for tok in body.split(","):
        tok = tok.strip()
        if re.fullmatch(r"\$[0-9A-Fa-f]{1,2}", tok):
            vals.append(int(tok[1:], 16))
        elif re.fullmatch(r"\d{1,3}", tok) and int(tok) <= 0xFF:
            vals.append(int(tok))
        else:
            return None
    return vals


def _asm_label_lines(lines: list[str], label: str) -> tuple[int, list[tuple[int, str]]] | None:
    """Return (label_line_no, [(line_no, comment-stripped text), ...]) after `label:`."""
    for i, raw in enumerate(lines):
        if raw.split(";", 1)[0].strip() == f"{label}:":
            out = [(j + 1, lines[j].split(";", 1)[0].strip()) for j in range(i + 1, len(lines))]
            return i + 1, out
    return None


def parse_weather_swap_asm(text: str) -> dict[str, Any]:
    """Parse Weather_SpriteSwapTable + Weather_BiomeClass. Structural problems go in `errors`."""
    lines = text.splitlines()
    spec: dict[str, Any] = {"present": True, "entries": [], "biome_class": [], "errors": []}
    errors = spec["errors"]

    biome = _asm_label_lines(lines, "Weather_BiomeClass")
    if biome is None:
        errors.append({"kind": "biome_class_missing", "detail": "Weather_BiomeClass: label not found"})
    else:
        for line_no, body in biome[1]:
            if not body:
                continue
            m = re.match(r"db\s+(.*)$", body, re.I)
            if not m:
                break
            vals = _asm_db_values(m.group(1))
            if vals is None:
                errors.append({"kind": "biome_class_malformed", "line": line_no, "detail": body})
                break
            spec["biome_class"].extend(vals)
        if len(spec["biome_class"]) != WEATHER_BIOME_COUNT:
            errors.append({
                "kind": "biome_class_size",
                "detail": f"{len(spec['biome_class'])} bytes, expected {WEATHER_BIOME_COUNT}",
            })

    table = _asm_label_lines(lines, "Weather_SpriteSwapTable")
    if table is None:
        errors.append({"kind": "swap_table_missing", "detail": "Weather_SpriteSwapTable: label not found"})
        return spec
    terminated = False
    for line_no, body in table[1]:
        if not body:
            continue
        m = re.match(r"db\s+(.*)$", body, re.I)
        if not m:
            break  # next label / directive before $FF
        vals = _asm_db_values(m.group(1))
        if vals is None or not vals:
            errors.append({"kind": "malformed_entry", "line": line_no, "detail": body})
            continue
        if vals[0] == 0xFF:  # Weather_SwapSpriteID stops on req_sheet == $FF
            terminated = True
            if len(vals) != 1:
                errors.append({"kind": "malformed_entry", "line": line_no, "detail": f"terminator with extra bytes: {body}"})
            break
        if len(vals) != 4:
            errors.append({
                "kind": "malformed_entry",
                "line": line_no,
                "detail": f"{len(vals)} bytes, expected 4 (req_sheet, src, dst, min_tier): {body}",
            })
            continue
        req, src, dst, tier = vals
        spec["entries"].append({"line": line_no, "req_sheet": req, "src": src, "dst": dst, "min_tier": tier})
    if not terminated:
        errors.append({"kind": "unterminated_table", "line": table[0], "detail": "no `db $FF` terminator"})
    return spec


def load_weather_swap_spec(root: Path = ROOT) -> dict[str, Any]:
    path = root / WEATHER_ASM_REL
    if not path.exists():
        return {"present": False, "entries": [], "biome_class": [], "errors": []}
    return parse_weather_swap_asm(path.read_text(encoding="utf-8", errors="ignore"))


def _weather_entry_fields(e: dict[str, Any]) -> dict[str, Any]:
    return {
        "line": e["line"],
        "req_sheet": f"0x{e['req_sheet']:02X}",
        "src_sprite": f"0x{e['src']:02X}",
        "dst_sprite": f"0x{e['dst']:02X}",
        "min_tier": e["min_tier"],
    }


def validate_weather_swaps(
    spec: dict[str, Any],
    area_records: list[dict[str, Any]],
    contracts: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Static check that every Weather_SpriteSwapTable swap that can fire has its dst sheet loaded."""
    if not spec.get("present"):
        return []
    findings: list[dict[str, Any]] = [{"source": str(WEATHER_ASM_REL), **err} for err in spec["errors"]]
    known = set(SPRITE_SHEET_RULES) | set(PAGE0_INDEPENDENT_SPRITES) | set(DYNAMIC_VRAM_SPRITES)
    for e in spec["entries"]:
        fields = _weather_entry_fields(e)
        if e["min_tier"] not in WEATHER_SWAP_TIERS:
            findings.append({"kind": "malformed_entry", **fields, "detail": "min_tier must be 2 (Rain) or 3 (Storm)"})
        if not 0x74 <= e["req_sheet"] <= 0xFE:
            findings.append({"kind": "malformed_entry", **fields, "detail": "req_sheet is not a global sprite sheet ($74-$FE)"})
        if e["src"] not in known or e["src"] >= 0xF3:
            findings.append({"kind": "unknown_sprite", **fields, "detail": "src_sprite has no sprite rule"})
        rule = SPRITE_SHEET_RULES.get(e["dst"])
        if rule is None:
            findings.append({"kind": "unknown_sprite", **fields, "detail": "dst_sprite has no SPRITE_SHEET_RULES entry"})
            continue
        backing = set(rule["sheets"]) | (set(rule["alt_slot"][1]) if rule.get("alt_slot") else set())
        if e["req_sheet"] not in backing:
            findings.append({
                "kind": "req_sheet_cannot_back_dst",
                **fields,
                "dst_name": rule["name"],
                "expected_sheets": [f"0x{x:02X}" for x in sorted(backing)],
            })

    biome = spec.get("biome_class") or []
    entries = spec["entries"]
    seen: set[tuple[int, int, int]] = set()
    for rec in area_records:
        m = rec["map_id"]
        if m >= WEATHER_BIOME_COUNT or m >= len(biome) or biome[m] not in WEATHER_SWAP_CLASSES:
            continue
        if rec["spr_gfx"] >= MAX_VALID_SPRITE_BLOCKSET:
            continue  # Weather_IsSheetLoaded refuses $0AA3 >= $90
        loaded = set(rec["sheets"]) - {0}
        for sid in sorted(rec["sprite_ids"]):
            for tier in WEATHER_SWAP_TIERS:
                # Weather_SwapSpriteID applies the first matching entry only.
                hit = next(
                    (
                        (i, e) for i, e in enumerate(entries)
                        if e["src"] == sid and tier >= e["min_tier"] and e["req_sheet"] in loaded
                    ),
                    None,
                )
                if hit is None:
                    continue
                idx, e = hit
                key = (m, rec["phase"], idx)
                if key in seen or e["dst"] not in SPRITE_SHEET_RULES:
                    continue
                seen.add(key)
                mm = _check_sprite_rule(
                    e["dst"], rec["sheets"], "ow", m, rec["phase"], rec["spr_gfx"],
                    effective_sheets=rec.get("effective_sheets"), contracts=contracts,
                )
                if mm is not None:
                    findings.append({
                        "kind": "area_missing_dst_sheet",
                        **_weather_entry_fields(e),
                        "map_id": f"0x{m:02X}",
                        "parent_id": f"0x{rec['parent_id']:02X}",
                        "phase": rec["phase"],
                        "biome_class": biome[m],
                        "spr_gfx": f"0x{rec['spr_gfx']:02X}",
                        "dst_name": mm["sprite_name"],
                        "required_slot": mm["required_slot"],
                        "loaded_sheet": mm["loaded_sheet"],
                        "expected_sheets": mm["expected_sheets"],
                        "all_loaded_sheets": mm["all_loaded_sheets"],
                    })
    return findings


def _catalog_placement(
    sid: int, subtype: int, layer: int, x: int, y: int, overlord: bool,
    scene: dict[str, Any], contracts: dict[str, Any],
) -> dict[str, Any]:
    """Describe the existing checker's rule, including its alternate slot."""
    record = {"id": sid, "subtype": subtype, "layer": layer, "x": x, "y": y}
    if overlord:
        return {**record, "sheet_status": "overlord"}
    sheets = scene["loaded_sheets"]
    args = (sid, scene["scope"], scene["area"], scene["phase"], scene["spriteset"])
    rule = _resolve_sprite_requirement(*args, sheets, contracts)
    if rule is None:
        if sid in PAGE0_INDEPENDENT_SPRITES:
            # The placed mine wedge checks the cart sheet, with a static-chip fallback.
            if sid == 0xB7 and subtype in (3, 4) and scene["scope"] == "dungeon" and scene["area"] != 0xBB:
                return {**record, "sheet_status": "fallback_capable",
                        "art": "cart_sheet" if sheets[1] == 0x82 else "fixed_sheet_chips"}
            return {**record, "sheet_status": "fixed_page", "rule_name": PAGE0_INDEPENDENT_SPRITES[sid]}
        return {**record, "sheet_status": "runtime_graphics"}
    name, slot, allowed, alt = rule
    if slot < 0:
        return {**record, "sheet_status": "unmapped"}
    choices = [{"slot": slot, "sheets": sorted(allowed)}]
    if alt:
        choices.append({"slot": alt[0], "sheets": sorted(alt[1])})
    mismatch = _check_sprite_rule(sid, sheets, *args[1:],
                                  effective_sheets=scene["effective_sheets"], contracts=contracts)
    return {**record, "sheet_status": "mismatch" if mismatch else "matches_rule",
            "rule_name": name, "accepted_slots": choices}


def scan_rom_sprite_compat(
    rom: bytes,
    root: Path = ROOT,
    weather_spec: dict[str, Any] | None = None,
    *, catalog: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run complete overworld (192 maps x 3 phases) + dungeon (296/320-room) audit."""
    custom_names = load_custom_sprite_names(root)
    custom_spr_sheets = load_custom_3bpp_sprite_sheets(root)
    sheet_worlds = load_custom_3bpp_sprite_sheet_worlds(root)
    contracts = parse_runtime_vram_contracts(root)
    oosg_info = _decode_oosg_header(rom)
    if oosg_info is not None and oosg_info["window_bank_pc"] >= 0:
        wb = oosg_info["window_bank_pc"]
        oosg_info["bank_bytes"] = rom[wb:wb + oosg_info["stride"]]
    capacity, native_tables = ctp._native_table_addresses(rom)
    tail_bank = native_tables.get("_tail_actor_bank", 0x4C)
    map32 = ctp.decode_map32_table(rom)
    tile16 = sic.decode_tile16_table(rom)
    ow_tt = list(rom[sic.PC_TILETYPE:sic.PC_TILETYPE + 0x200])

    # Pre-cache parent area grids for terrain checks
    area_grid_cache: dict[int, tuple[list[list[int]], int]] = {}

    def get_parent_and_grid(m: int) -> tuple[int, int, list[list[int]]]:
        if m < 0xA0:
            parent = sic.area_parent_id(rom, m)
            sz = rom[0x1788D + parent] if sic.zs_version(rom) >= 3 else 0
        else:
            parent = rom[native_tables["parent"] + m]
            sz = rom[native_tables["area_size"] + parent]
        if parent in area_grid_cache:
            g, cached_sz = area_grid_cache[parent]
            return parent, cached_sz, g
        nw = ctp.decode_map16_grid(rom, parent, map32, native_tables)
        if sz == 1:
            ne = ctp.decode_map16_grid(rom, parent + 1, map32, native_tables)
            sw = ctp.decode_map16_grid(rom, parent + 8, map32, native_tables)
            se = ctp.decode_map16_grid(rom, parent + 9, map32, native_tables)
            g = [nw[r] + ne[r] for r in range(32)] + [sw[r] + se[r] for r in range(32)]
        elif sz == 2:
            ne = ctp.decode_map16_grid(rom, parent + 1, map32, native_tables)
            g = [nw[r] + ne[r] for r in range(32)]
        elif sz == 3:
            sw = ctp.decode_map16_grid(rom, parent + 8, map32, native_tables)
            g = nw + sw
        else:
            g = nw
        area_grid_cache[parent] = (g, sz)
        return parent, sz, g

    def ow_spr_meta(m: int, parent: int, phase: int) -> tuple[int, int]:
        if parent < 0x40:
            sg = rom[OW_SPR_GFX_PC + parent + phase * 0x40]
            sp = rom[OW_SPR_PAL_PC + parent + phase * 0x40]
        elif parent < 0x80:
            sg = rom[OW_SPR_GFX_PC + parent + 0x80]
            sp = rom[OW_SPR_PAL_PC + parent + 0x80]
        elif parent < 0xA0:
            sg = rom[SW_SPR_GFX_PC + (parent - 0x80)]
            sp = rom[SW_SPR_PAL_PC + (parent - 0x80)]
        else:
            gk = ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2")[phase]
            pk = ("special_sprite_palettes", "special_sprite_palettes_phase1", "special_sprite_palettes_phase2")[phase]
            sg = rom[native_tables[gk] + parent]
            sp = rom[native_tables[pk] + parent]
        return sg, sp

    ow_palette_oob: list[dict[str, Any]] = []
    ow_invalid_sheet_fmt: list[dict[str, Any]] = []
    ow_sheet_mismatches: list[dict[str, Any]] = []
    ow_unmapped_sprites: list[dict[str, Any]] = []
    ow_runtime_vram_collisions: list[dict[str, Any]] = []
    ow_water_terrain: list[dict[str, Any]] = []
    ow_phase_palette_parity: list[dict[str, Any]] = []
    special_ow_table: list[dict[str, Any]] = []
    ow_area_records: list[dict[str, Any]] = []

    seen_pal_oob: set[tuple[int, int]] = set()
    seen_fmt: set[tuple[int, int, int]] = set()

    for m in range(capacity):
        parent, sz, grid = get_parent_and_grid(m)
        world_id = _world_id_for_ow(m)
        is_special = m >= 0x80
        sw_phases: dict[str, Any] = {}
        phase_sids: dict[int, set[int]] = {}
        phase_pal: dict[int, int] = {}

        for phase in range(3):
            sg, sp = ow_spr_meta(m, parent, phase)
            sheets = decode_sprite_blockset(rom, sg)
            phase_pal[phase] = sp

            # Check 1: Sprite palette OOB (>= $14)
            if sp >= MAX_VALID_OW_SPR_PAL and (m, phase) not in seen_pal_oob:
                seen_pal_oob.add((m, phase))
                ow_palette_oob.append({
                    "map_id": f"0x{m:02X}",
                    "parent_id": f"0x{parent:02X}",
                    "phase": phase,
                    "spr_pal": f"0x{sp:02X}",
                    "max_valid": f"0x{MAX_VALID_OW_SPR_PAL - 1:02X}",
                })

            # Check 2: Invalid 2bpp/3bpp sheet format or OOB spriteset index
            if sg >= MAX_VALID_SPRITE_BLOCKSET:
                fkey = (m, phase, -1)
                if fkey not in seen_fmt:
                    seen_fmt.add(fkey)
                    ow_invalid_sheet_fmt.append({
                        "map_id": f"0x{m:02X}",
                        "parent_id": f"0x{parent:02X}",
                        "phase": phase,
                        "spr_gfx": f"0x{sg:02X}",
                        "slot": -1,
                        "sheet": "OOB",
                        "reason": "sprite_blockset_index_oob",
                        "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
                    })
            for b in _check_sheet_format(sheets, custom_spr_sheets, world_id, sheet_worlds, oosg_info):
                fkey = (m, phase, b["slot"])
                if fkey not in seen_fmt:
                    seen_fmt.add(fkey)
                    ow_invalid_sheet_fmt.append({
                        "map_id": f"0x{m:02X}",
                        "parent_id": f"0x{parent:02X}",
                        "phase": phase,
                        "spr_gfx": f"0x{sg:02X}",
                        **b,
                        "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
                    })

            # Read sprite list for (m, phase), separating OW overlords/spawners ($F3-$FF).
            # Child screens of multi-screen areas (m != parent: Large/Wide/Tall) never have
            # their own sprite stream loaded at runtime ($8A always resolves to parent, whose
            # stream spans 0..63 across all child quadrants), so skip unreachable child streams.
            sprs: list[tuple[int, int, int]] = []
            is_child_screen = m != parent
            p = -1
            if not is_child_screen:
                if m < 0xA0:
                    ptr = ctp.read_u16(rom, OW_SPR_PTRS_EXPANDED[phase] + m * 2)
                    p = ctp.snes_to_pc(0x090000 | ptr) if ptr >= 0x8000 else -1
                else:
                    nt_key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[phase]
                    if nt_key in native_tables:
                        ptr = ctp.read_u16(rom, native_tables[nt_key] + m * 2)
                        p = ctp.snes_to_pc((tail_bank << 16) | ptr) if ptr >= 0x8000 else -1

            catalog_actors = []
            if p >= 0:
                while p + 2 < len(rom) and rom[p] != 0xFF and len(sprs) < 64:
                    sy, sx, sid = rom[p] & 0x3F, rom[p + 1] & 0x3F, rom[p + 2]
                    p += 3
                    if catalog is not None:
                        catalog_actors.append((sid, 0, 0, sx, sy, sid >= 0xF3))
                    if sid >= 0xF3:
                        continue  # OW Overlord / Boulder spawner ($F3-$FF)
                    sprs.append((sy, sx, sid))
            phase_sids[phase] = {s[2] for s in sprs}
            eff_sheets = _compute_effective_sheets(sheets, "ow", m, sg, phase_sids[phase], contracts)
            if catalog is not None:
                scene = {"scope": "ow", "area": m, "parent_map": parent, "phase": phase, "spriteset": sg,
                         "loaded_sheets": sheets, "effective_sheets": eff_sheets}
                if not is_child_screen and (p < 0 or p >= len(rom) or rom[p] != 0xFF):
                    scene["read_error"] = "invalid or unterminated sprite stream"
                scene["actors"] = [_catalog_placement(*actor, scene, contracts) for actor in catalog_actors]
                catalog.append(scene)
            ow_area_records.append({
                "map_id": m,
                "parent_id": parent,
                "phase": phase,
                "spr_gfx": sg,
                "sheets": sheets,
                "effective_sheets": eff_sheets,
                "sprite_ids": phase_sids[phase],
            })

            if is_special:
                sw_phases[f"p{phase}"] = {
                    "spr_gfx": f"0x{sg:02X}",
                    "sheets": [f"0x{x:02X}" for x in sheets],
                    "spr_pal": f"0x{sp:02X}",
                    "sprites": [f"0x{s[2]:02X}@({s[1]},{s[0]})" for s in sprs],
                }

            for sy, sx, sid in sprs:
                resolved = _resolve_sprite_requirement(sid, "ow", m, phase, sg, eff_sheets, contracts)
                if resolved is not None and resolved[1] < 0:
                    ow_unmapped_sprites.append({
                        "map_id": f"0x{m:02X}",
                        "parent_id": f"0x{parent:02X}",
                        "phase": phase,
                        "spr_gfx": f"0x{sg:02X}",
                        "pos": [sx, sy],
                        "sprite_id": f"0x{sid:02X}",
                        "sprite_name": custom_names.get(sid, f"Unknown_0x{sid:02X}"),
                        "all_loaded_sheets": [f"0x{x:02X}" for x in eff_sheets],
                    })
                else:
                    mm = _check_sprite_rule(
                        sid, sheets, "ow", m, phase, sg, effective_sheets=eff_sheets, contracts=contracts
                    )
                    if mm is not None:
                        ow_sheet_mismatches.append({
                            "map_id": f"0x{m:02X}",
                            "parent_id": f"0x{parent:02X}",
                            "phase": phase,
                            "spr_gfx": f"0x{sg:02X}",
                            "pos": [sx, sy],
                            **mm,
                        })

                # Check 4: Water-enemy terrain compatibility
                if sid in WATER_ONLY_SPRITES or sid in COASTAL_WATER_SPRITES:
                    is_strict_water = sid in WATER_ONLY_SPRITES
                    name = WATER_ONLY_SPRITES.get(sid) or COASTAL_WATER_SPRITES[sid]
                    if 0 <= sy < len(grid) and 0 <= sx < len(grid[0]):
                        tid = grid[sy][sx]
                        tts = [effective_tile8_type(m, w, ow_tt) for w in tile16[tid]]
                        if not _is_valid_water_terrain(m, tts):
                            ow_water_terrain.append({
                                "severity": "error" if is_strict_water else "warn",
                                "map_id": f"0x{m:02X}",
                                "parent_id": f"0x{parent:02X}",
                                "area_size": sz,
                                "phase": phase,
                                "sprite_id": f"0x{sid:02X}",
                                "sprite_name": name,
                                "pos": [sx, sy],
                                "tile16": f"0x{tid:03X}",
                                "tile_types": [f"0x{t:02X}" for t in tts],
                                "reason": "placed_on_dry_land",
                            })
                    else:
                        ow_water_terrain.append({
                            "severity": "error",
                            "map_id": f"0x{m:02X}",
                            "parent_id": f"0x{parent:02X}",
                            "area_size": sz,
                            "phase": phase,
                            "sprite_id": f"0x{sid:02X}",
                            "sprite_name": name,
                            "pos": [sx, sy],
                            "tile16": "OOB",
                            "tile_types": [],
                            "reason": f"coords_oob_for_grid_{len(grid[0])}x{len(grid)}",
                        })

            # Check 5: Runtime VRAM / sheet override collisions on (m, phase)
            for col in _detect_runtime_vram_collisions(
                sprs, sheets, "ow", m, phase, sg, contracts
            ):
                ow_runtime_vram_collisions.append({
                    "map_id": f"0x{m:02X}",
                    "parent_id": f"0x{parent:02X}",
                    "phase": phase,
                    "spr_gfx": f"0x{sg:02X}",
                    **col,
                })

        # Check 6 (advisory): Day/Night/Peacetime sprite-palette parity audit
        all_sids = sorted({sid for s in phase_sids.values() for sid in s})
        shared_diffs: list[dict[str, Any]] = []
        for sid in all_sids:
            ph_pals = {ph: phase_pal[ph] for ph in range(3) if sid in phase_sids.get(ph, ())}
            if len(set(ph_pals.values())) > 1:
                sname = (
                    custom_names.get(sid)
                    or (SPRITE_SHEET_RULES[sid]["name"] if sid in SPRITE_SHEET_RULES else f"Spr_0x{sid:02X}")
                )
                shared_diffs.append({
                    "sprite_id": f"0x{sid:02X}",
                    "sprite_name": sname,
                    "phase_palettes": {f"p{ph}": f"0x{pal:02X}" for ph, pal in sorted(ph_pals.items())},
                })
        if shared_diffs:
            ow_phase_palette_parity.append({
                "severity": "warn",
                "kind": "multi_phase_sprite_pal_drift",
                "map_id": f"0x{m:02X}",
                "parent_id": f"0x{parent:02X}",
                "is_peacetime_map": m in PEACETIME_OW_MAPS,
                "phase_palettes": {f"p{ph}": f"0x{phase_pal[ph]:02X}" for ph in range(3)},
                "sprites": shared_diffs,
            })
        elif m in PEACETIME_OW_MAPS and phase_sids.get(0) and (
            phase_pal[0] != phase_pal[1] or phase_pal[0] != phase_pal[2]
        ):
            p0_list = []
            for sid in sorted(phase_sids[0]):
                sname = (
                    custom_names.get(sid)
                    or (SPRITE_SHEET_RULES[sid]["name"] if sid in SPRITE_SHEET_RULES else f"Spr_0x{sid:02X}")
                )
                p0_list.append({
                    "sprite_id": f"0x{sid:02X}",
                    "sprite_name": sname,
                    "phase_palettes": {"p0": f"0x{phase_pal[0]:02X}"},
                })
            ow_phase_palette_parity.append({
                "severity": "warn",
                "kind": "peacetime_pal_divergence",
                "map_id": f"0x{m:02X}",
                "parent_id": f"0x{parent:02X}",
                "is_peacetime_map": True,
                "phase_palettes": {f"p{ph}": f"0x{phase_pal[ph]:02X}" for ph in range(3)},
                "sprites": p0_list,
            })

        if is_special:
            if m < 0xA0:
                main_pal = rom[sic.PC_ZS_MAIN_PAL_ARR + m]
                pal_set = rom[0x4C635 + m]
                bg_col = ctp.read_u16(rom, sic.PC_ZS_CUSTOM_BG_PAL + m * 2)
                music_b = rom[0x14403 + (m - 0x40)]
            else:
                main_pal = rom[native_tables["main_palette"] + m]
                pal_set = rom[native_tables["palette_set"] + m]
                bg_col = ctp.read_u16(rom, native_tables["bg_color"] + m * 2)
                music_b = rom[native_tables["music_phase1"] + m]
            special_ow_table.append({
                "map_id": f"0x{m:02X}",
                "parent_id": f"0x{parent:02X}",
                "area_size": sz,
                "main_pal": f"0x{main_pal:02X}",
                "pal_set": f"0x{pal_set:02X}",
                "bg_color": f"0x{bg_col:04X}",
                "music_rom": f"0x{music_b:02X}",
                **sw_phases,
            })

    # --- Dungeon Rooms ($000-$127, or $000-$13F/$14F under OOSR v1/v2) ---
    dun_invalid_sheet_fmt: list[dict[str, Any]] = []
    dun_sheet_mismatches: list[dict[str, Any]] = []
    dun_unmapped_sprites: list[dict[str, Any]] = []
    dun_runtime_vram_collisions: list[dict[str, Any]] = []
    layout = RoomLayout.read(rom)
    total_rooms = layout.count
    spr_tbl_pc = lorom_span(rom, 0x090000 | ctp.read_u16(rom, ROOMS_SPRITE_PTR_PC), LEGACY_ROOM_COUNT * 2)
    sprite_tables = [(0, spr_tbl_pc)]
    for start, end, address in (
        (LEGACY_ROOM_COUNT, min(V2_BASE, total_rooms), layout.sprite_table_v1),
        (V2_BASE, total_rooms, layout.sprite_table_v2),
    ):
        if end > start:
            if (address >> 16) & 0x7F != 0x09:
                raise ValueError(f"Invalid OOSR sprite table bank at ${address:06X}")
            sprite_tables.append((start, lorom_span(rom, address, (end - start) * 2)))

    unreadable_headers = []
    for room_id in range(total_rooms):
        rh = sic.read_room_header(rom, room_id, layout)
        if not rh:
            unreadable_headers.append(room_id)
            continue
        ss = rh["spriteset"]
        effective_ss = ss if (room_id == 0x00C9 and ss == 0x22) else (ss + 0x40)
        sheets = decode_sprite_blockset(rom, effective_ss)
        for b in _check_sheet_format(sheets, custom_spr_sheets, 3, sheet_worlds, oosg_info):
            dun_invalid_sheet_fmt.append({
                "room_id": f"0x{room_id:04X}",
                "spriteset": f"0x{ss:02X}",
                **b,
                "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
            })
        first_room, table = next(row for row in reversed(sprite_tables) if row[0] <= room_id)
        ptr = ctp.read_u16(rom, table + 2 * (room_id - first_room))
        p = ctp.snes_to_pc(0x090000 | ptr) + 1  # skip sort byte
        eff_sheets = _compute_effective_sheets(sheets, "dungeon", room_id, effective_ss, set(), contracts)
        scene = {"scope": "dungeon", "area": room_id, "phase": -1, "spriteset": effective_ss,
                 "room_spriteset": ss,
                 "loaded_sheets": sheets, "effective_sheets": eff_sheets, "actors": []}
        seen_in_room = 0
        room_sprs: list[tuple[int, int, int]] = []
        while p + 2 < len(rom) and rom[p] != 0xFF and seen_in_room < 64:
            b0, b1, sid = rom[p], rom[p + 1], rom[p + 2]
            sy, sx = b0 & 0x1F, b1 & 0x1F
            seen_in_room += 1
            p += 3
            if sid == 0xE4 and b0 in (0xFD, 0xFE):
                continue  # BigKey ($FD) / SmallKey ($FE) drop marker attached to previous sprite
            if catalog is not None:
                subtype = ((b1 >> 5) & 7) | ((b0 & 0x60) >> 2)
                scene["actors"].append(_catalog_placement(
                    sid, subtype, b0 >> 7, sx, sy, b1 >= 0xE0, scene, contracts))
            if b1 >= 0xE0:
                continue  # Underworld Overlord ($09:C353 CMP #$E0)
            room_sprs.append((sy, sx, sid))
            resolved = _resolve_sprite_requirement(sid, "dungeon", room_id, -1, effective_ss, sheets, contracts)
            if resolved is not None and resolved[1] < 0:
                dun_unmapped_sprites.append({
                    "room_id": f"0x{room_id:04X}",
                    "spriteset": f"0x{ss:02X}",
                    "blockset": rh["blockset"],
                    "palette": rh["palette"],
                    "pos": [sx, sy],
                    "sprite_id": f"0x{sid:02X}",
                    "sprite_name": custom_names.get(sid, f"Unknown_0x{sid:02X}"),
                    "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
                })
                continue
            mm = _check_sprite_rule(sid, sheets, "dungeon", room_id, -1, effective_ss, effective_sheets=eff_sheets, contracts=contracts)
            if mm is not None:
                dun_sheet_mismatches.append({
                    "room_id": f"0x{room_id:04X}",
                    "spriteset": f"0x{ss:02X}",
                    "blockset": rh["blockset"],
                    "palette": rh["palette"],
                    "pos": [sx, sy],
                    **mm,
                })

        if catalog is not None:
            if ptr < 0x8000 or p >= len(rom) or rom[p] != 0xFF:
                scene["read_error"] = "invalid or unterminated sprite stream"
            catalog.append(scene)
        for col in _detect_runtime_vram_collisions(
            room_sprs, sheets, "dungeon", room_id, -1, effective_ss, contracts
        ):
            dun_runtime_vram_collisions.append({
                "room_id": f"0x{room_id:04X}",
                "spriteset": f"0x{ss:02X}",
                "blockset": rh["blockset"],
                "palette": rh["palette"],
                **col,
            })

    if weather_spec is None:
        weather_spec = load_weather_swap_spec(root)
    weather_swap_unbacked = validate_weather_swaps(weather_spec, ow_area_records, contracts)

    return {
        "overworld_maps_scanned": capacity,
        "dungeon_room_capacity": total_rooms,
        "dungeon_rooms_scanned": total_rooms - len(unreadable_headers),
        "dungeon_room_headers_unreadable": unreadable_headers,
        "weather_swap_table_present": bool(weather_spec.get("present")),
        "weather_swap_entries": len(weather_spec.get("entries", [])),
        "summary": {
            "ow_palette_oob": len(ow_palette_oob),
            "ow_invalid_sheet_fmt": len(ow_invalid_sheet_fmt),
            "ow_sheet_mismatches": len(ow_sheet_mismatches),
            "ow_unmapped_sprites": len(ow_unmapped_sprites),
            "ow_runtime_vram_collisions": len(ow_runtime_vram_collisions),
            "ow_water_terrain_errors": sum(1 for x in ow_water_terrain if x["severity"] == "error"),
            "ow_water_terrain_warns": sum(1 for x in ow_water_terrain if x["severity"] == "warn"),
            "ow_phase_palette_parity_warns": len(ow_phase_palette_parity),
            "dungeon_invalid_sheet_fmt": len(dun_invalid_sheet_fmt),
            "dungeon_sheet_mismatches": len(dun_sheet_mismatches),
            "dungeon_unmapped_sprites": len(dun_unmapped_sprites),
            "dungeon_runtime_vram_collisions": len(dun_runtime_vram_collisions),
            "weather_swap_unbacked": len(weather_swap_unbacked),
        },
        "ow_palette_oob": ow_palette_oob,
        "ow_invalid_sheet_fmt": ow_invalid_sheet_fmt,
        "ow_sheet_mismatches": ow_sheet_mismatches,
        "ow_unmapped_sprites": ow_unmapped_sprites,
        "ow_runtime_vram_collisions": ow_runtime_vram_collisions,
        "ow_water_terrain": ow_water_terrain,
        "ow_phase_palette_parity": ow_phase_palette_parity,
        "dungeon_invalid_sheet_fmt": dun_invalid_sheet_fmt,
        "dungeon_sheet_mismatches": dun_sheet_mismatches,
        "dungeon_unmapped_sprites": dun_unmapped_sprites,
        "dungeon_runtime_vram_collisions": dun_runtime_vram_collisions,
        "weather_swap_unbacked": weather_swap_unbacked,
        "special_ow_audit": special_ow_table,
    }


def format_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "# Sprite-Sheet, Sprite-Palette, Runtime VRAM & Terrain Compatibility Audit",
        "",
        f"- **Overworld maps scanned:** {report['overworld_maps_scanned']} (all 3 phases)",
        f"- **Dungeon rooms scanned:** {report['dungeon_rooms_scanned']} of {report['dungeon_room_capacity']}",
        f"- **OW Sprite Palette OOB (`>= $14`):** {s['ow_palette_oob']}",
        f"- **OW Invalid Sprite Sheet Format (2bpp/3bpp/world):** {s['ow_invalid_sheet_fmt']}",
        f"- **OW Sprite-Sheet Mismatches:** {s['ow_sheet_mismatches']}",
        f"- **OW Unmapped Sprites:** {s.get('ow_unmapped_sprites', 0)}",
        f"- **OW Runtime VRAM Collisions:** {s.get('ow_runtime_vram_collisions', 0)}",
        f"- **OW Water Enemies on Dry Land:** {s['ow_water_terrain_errors']} errors, {s['ow_water_terrain_warns']} coastal warns",
        f"- **OW Day/Night/Peacetime Palette Parity:** {s['ow_phase_palette_parity_warns']} warns",
        f"- **Dungeon Invalid Sprite Sheet Format:** {s['dungeon_invalid_sheet_fmt']}",
        f"- **Dungeon Sprite-Sheet Mismatches:** {s['dungeon_sheet_mismatches']}",
        f"- **Dungeon Unmapped Sprites:** {s.get('dungeon_unmapped_sprites', 0)}",
        f"- **Dungeon Runtime VRAM Collisions:** {s.get('dungeon_runtime_vram_collisions', 0)}",
        f"- **Weather Swaps Unbacked (`Weather_SpriteSwapTable`):** {s.get('weather_swap_unbacked', 0)}",
        "",
    ]

    if report.get("weather_swap_unbacked"):
        lines += [
            "## Weather Sprite Swaps Unbacked (`Overworld/weather_dynamic.asm`)",
            "",
            "| Kind | Line | Entry (req/src/dst/tier) | Map | Phase | Loaded | Detail |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in report["weather_swap_unbacked"]:
            entry = (
                f"`{r['req_sheet']}/{r['src_sprite']}/{r['dst_sprite']}/{r['min_tier']}`"
                if "req_sheet" in r else ""
            )
            detail = r.get("detail") or (
                f"expects {'/'.join(r.get('expected_sheets', []))}" if r.get("expected_sheets") else ""
            )
            lines.append(
                f"| {r['kind']} | {r.get('line', '')} | {entry} | `{r.get('map_id', '')}` | {r.get('phase', '')} | "
                f"`{'/'.join(r.get('all_loaded_sheets', []))}` | {detail} |"
            )
        lines.append("")

    if report["ow_palette_oob"]:
        lines += ["## Overworld Out-of-Bounds Sprite Palettes (`>= $14`)", "", "| Map | Parent | Phase | SprPal |", "|---|---|---|---|"]
        seen = set()
        for r in report["ow_palette_oob"]:
            key = (r["map_id"], r["spr_pal"])
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"| `{r['map_id']}` | `{r['parent_id']}` | {r['phase']} | `{r['spr_pal']}` |")
        lines.append("")

    if report["ow_invalid_sheet_fmt"]:
        lines += ["## Overworld Invalid Sprite Sheet Formats (2bpp / 3bpp / World)", "", "| Map | Phase | SprGfx | Slot | Sheet | Reason |", "|---|---|---|---|---|---|"]
        seen = set()
        for r in report["ow_invalid_sheet_fmt"]:
            key = (r["map_id"], r["spr_gfx"], r["slot"], r["sheet"], r["reason"])
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"| `{r['map_id']}` | {r['phase']} | `{r['spr_gfx']}` | {r['slot']} | `{r['sheet']}` | {r['reason']} |")
        lines.append("")

    if report["ow_sheet_mismatches"]:
        lines += ["## Overworld Sprite-Sheet Mismatches", "", "| Map | Phase | Pos | Sprite | SprGfx | Slot | Loaded | Expected |", "|---|---|---|---|---|---|---|---|"]
        for r in report["ow_sheet_mismatches"]:
            lines.append(
                f"| `{r['map_id']}` | {r['phase']} | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | `{r['spr_gfx']}` | {r['required_slot']} | "
                f"`{r['loaded_sheet']}` | `{'/'.join(r['expected_sheets'])}` |"
            )
        lines.append("")

    if report.get("ow_runtime_vram_collisions"):
        lines += ["## Overworld Runtime VRAM / Sheet Collisions", "", "| Map | Phase | SprGfx | Writer | Victim | Slot | Overwrite | Expected |", "|---|---|---|---|---|---|---|---|"]
        for r in report["ow_runtime_vram_collisions"]:
            lines.append(
                f"| `{r['map_id']}` | {r['phase']} | `{r['spr_gfx']}` | {r['writer']} | "
                f"`{r['victim_sprite_id']}` ({r['victim_sprite_name']}) | {r['colliding_slot']} | "
                f"`{r['overwritten_with']}` | `{'/'.join(r['expected_sheets'])}` |"
            )
        lines.append("")

    if report.get("ow_unmapped_sprites"):
        lines += ["## Overworld Unmapped Sprites", "", "| Map | Phase | Pos | Sprite | SprGfx | Loaded Sheets |", "|---|---|---|---|---|---|"]
        for r in report["ow_unmapped_sprites"]:
            lines.append(
                f"| `{r['map_id']}` | {r['phase']} | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | `{r['spr_gfx']}` | `{'/'.join(r['all_loaded_sheets'])}` |"
            )
        lines.append("")

    if report["ow_water_terrain"]:
        lines += ["## Water Enemies on Dry Land / OOB", "", "| Severity | Map | Phase | Pos | Sprite | Tile16 | TileTypes | Reason |", "|---|---|---|---|---|---|---|---|"]
        for r in report["ow_water_terrain"]:
            lines.append(
                f"| {r['severity'].upper()} | `{r['map_id']}` | {r['phase']} | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | `{r['tile16']}` | `{','.join(r['tile_types'])}` | {r['reason']} |"
            )
        lines.append("")

    if report.get("ow_phase_palette_parity"):
        lines += [
            "## Day/Night/Peacetime Sprite-Palette Parity Warnings",
            "",
            "| Map | Kind | p0 Pal | p1 (Day) Pal | p2 (Night) Pal | Affected Sprites |",
            "|---|---|---|---|---|---|",
        ]
        for r in report["ow_phase_palette_parity"]:
            pp = r["phase_palettes"]
            spr_txt = ", ".join(f"`{x['sprite_id']}` ({x['sprite_name']})" for x in r["sprites"])
            lines.append(
                f"| `{r['map_id']}` | {r['kind']} | `{pp['p0']}` | `{pp['p1']}` | `{pp['p2']}` | {spr_txt} |"
            )
        lines.append("")

    if report["dungeon_invalid_sheet_fmt"]:
        lines += ["## Dungeon Invalid Sprite Sheet Formats", "", "| Room | Spriteset | Slot | Sheet | Reason |", "|---|---|---|---|---|"]
        for r in report["dungeon_invalid_sheet_fmt"]:
            lines.append(f"| `{r['room_id']}` | `{r['spriteset']}` | {r['slot']} | `{r['sheet']}` | {r['reason']} |")
        lines.append("")

    if report["dungeon_sheet_mismatches"]:
        lines += ["## Dungeon Sprite-Sheet Mismatches", "", "| Room | Spriteset | Pos | Sprite | Slot | Loaded | Expected |", "|---|---|---|---|---|---|---|"]
        for r in report["dungeon_sheet_mismatches"]:
            lines.append(
                f"| `{r['room_id']}` | `{r['spriteset']}` | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | {r['required_slot']} | "
                f"`{r['loaded_sheet']}` | `{'/'.join(r['expected_sheets'])}` |"
            )
        lines.append("")

    if report.get("dungeon_runtime_vram_collisions"):
        lines += ["## Dungeon Runtime VRAM / Sheet Collisions", "", "| Room | Spriteset | Writer | Victim | Slot | Overwrite | Expected |", "|---|---|---|---|---|---|---|"]
        for r in report["dungeon_runtime_vram_collisions"]:
            lines.append(
                f"| `{r['room_id']}` | `{r['spriteset']}` | {r['writer']} | "
                f"`{r['victim_sprite_id']}` ({r['victim_sprite_name']}) | {r['colliding_slot']} | "
                f"`{r['overwritten_with']}` | `{'/'.join(r['expected_sheets'])}` |"
            )
        lines.append("")

    if report.get("dungeon_unmapped_sprites"):
        lines += ["## Dungeon Unmapped Sprites", "", "| Room | Spriteset | Pos | Sprite | Loaded Sheets |", "|---|---|---|---|---|"]
        for r in report["dungeon_unmapped_sprites"]:
            lines.append(
                f"| `{r['room_id']}` | `{r['spriteset']}` | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | `{'/'.join(r['all_loaded_sheets'])}` |"
            )
        lines.append("")

    return "\n".join(lines)


def report_dungeon_art(report: dict[str, Any]) -> int:
    """Group identical art requirements, keeping every affected room visible."""
    rooms_by_issue: dict[str, set[str]] = {}
    for row in report["dungeon_sheet_mismatches"]:
        issue = (f"{row['sprite_name']} ({row['sprite_id']}) needs slot {row['required_slot']} "
                 f"{'/'.join(row['expected_sheets'])}, loaded {row['loaded_sheet']}")
        rooms_by_issue.setdefault(issue, set()).add(row["room_id"])
    for row in report["dungeon_runtime_vram_collisions"]:
        issue = (f"{row['writer']} overwrites {row['victim_sprite_name']} "
                 f"({row['victim_sprite_id']}) slot {row['colliding_slot']}")
        if row.get("overlapping_tiles"):
            issue += " CHR " + ",".join(row["overlapping_tiles"])
        rooms_by_issue.setdefault(issue, set()).add(row["room_id"])
    for issue, rooms in sorted(rooms_by_issue.items()):
        print(f"[sprite art] {issue} in rooms {', '.join(sorted(rooms))}")
    return int(bool(rooms_by_issue))


def _raw_ratchet_record(category: str, item: dict[str, Any]) -> tuple[str, str, str, str, str]:
    """Return (base_key, scope, severity, location, message) for a raw report finding."""
    if category == "ow_palette_oob":
        loc = f"OW {item['map_id']} ph{item['phase']}"
        msg = f"sprite palette {item['spr_pal']} >= 0x14"
        key = f"ow_palette_oob:{item['map_id']}:ph{item['phase']}:pal={item['spr_pal']}"
        return (key, "ow", "ERROR", loc, msg)
    if category == "ow_invalid_sheet_fmt":
        loc = f"OW {item['map_id']} ph{item['phase']} slot{item['slot']}"
        msg = f"spriteset {item['spr_gfx']} sheet {item['sheet']}: {item['reason']}"
        key = (
            f"ow_invalid_sheet_fmt:{item['map_id']}:ph{item['phase']}:ss={item['spr_gfx']}:"
            f"slot={item['slot']}:sheet={item['sheet']}:{item['reason']}"
        )
        return (key, "ow", "ERROR", loc, msg)
    if category == "ow_sheet_mismatches":
        x, y = item["pos"]
        loc = f"OW {item['map_id']} ph{item['phase']} ({x},{y})"
        msg = (
            f"{item['sprite_id']} ({item['sprite_name']}) needs slot {item['required_slot']} "
            f"{'/'.join(item['expected_sheets'])}, loaded {item['loaded_sheet']}"
        )
        key = (
            f"ow_sheet_mismatches:{item['map_id']}:ph{item['phase']}:pos={x},{y}:"
            f"spr={item['sprite_id']}:slot={item['required_slot']}:loaded={item['loaded_sheet']}"
        )
        return (key, "ow", "ERROR", loc, msg)
    if category == "ow_unmapped_sprites":
        x, y = item["pos"]
        loc = f"OW {item['map_id']} ph{item['phase']} ({x},{y})"
        msg = f"unmapped sprite {item['sprite_id']} ({item['sprite_name']})"
        key = f"ow_unmapped_sprites:{item['map_id']}:ph{item['phase']}:pos={x},{y}:spr={item['sprite_id']}"
        return (key, "ow", "ERROR", loc, msg)
    if category == "ow_runtime_vram_collisions":
        loc = f"OW {item['map_id']} ph{item['phase']} slot{item['colliding_slot']}"
        msg = (
            f"{item['writer']} overwrites {item['victim_sprite_id']} ({item['victim_sprite_name']}) "
            f"with {item['overwritten_with']}"
        )
        key = (
            f"ow_runtime_vram_collisions:{item['map_id']}:ph{item['phase']}:writer={item['writer']}:"
            f"victim={item['victim_sprite_id']}:slot={item['colliding_slot']}:ow={item['overwritten_with']}"
        )
        return (key, "ow", "ERROR", loc, msg)
    if category == "ow_water_terrain":
        x, y = item["pos"]
        sev = "ERROR" if item["severity"] == "error" else "WARN"
        loc = f"OW {item['map_id']} ph{item['phase']} ({x},{y})"
        tt = ",".join(item.get("tile_types", []))
        msg = f"{item['sprite_id']} ({item['sprite_name']}) on tile16 {item['tile16']} [{tt}]"
        key = (
            f"ow_water_terrain:{item['severity']}:{item['map_id']}:ph{item['phase']}:"
            f"pos={x},{y}:spr={item['sprite_id']}:t16={item['tile16']}"
        )
        return (key, "ow", sev, loc, msg)
    if category == "ow_phase_palette_parity":
        pals = ",".join(f"{k}={v}" for k, v in sorted(item["phase_palettes"].items()))
        loc = f"OW {item['map_id']}"
        msg = f"day/night/peacetime sprite palette drift ({pals})"
        key = f"ow_phase_palette_parity:{item['map_id']}:pals={pals}"
        return (key, "ow", "WARN", loc, msg)
    if category == "weather_swap_unbacked":
        map_id = item.get("map_id", "*")
        phase = item.get("phase", "*")
        loc = f"OW {map_id} ph{phase}" if map_id != "*" else "Overworld/weather_dynamic.asm"
        if "req_sheet" in item:
            key = (
                f"weather_swap_unbacked:{item['kind']}:map={map_id}:ph={phase}:"
                f"{item['req_sheet']}->{item['src_sprite']}->{item['dst_sprite']}@t{item['min_tier']}"
            )
            msg = f"{item['kind']} ({item['req_sheet']}/{item['src_sprite']}->{item['dst_sprite']})"
        else:
            detail = item.get("detail", item.get("raw", ""))
            key = f"weather_swap_unbacked:{item['kind']}:{detail}"
            msg = f"{item['kind']}: {detail}"
        return (key, "ow", "ERROR", loc, msg)
    if category == "dungeon_invalid_sheet_fmt":
        loc = f"Room {item['room_id']} slot{item['slot']}"
        msg = f"spriteset {item['spriteset']} sheet {item['sheet']}: {item['reason']}"
        key = (
            f"dungeon_invalid_sheet_fmt:{item['room_id']}:ss={item['spriteset']}:"
            f"slot={item['slot']}:sheet={item['sheet']}:{item['reason']}"
        )
        return (key, "dungeon", "ERROR", loc, msg)
    if category == "dungeon_sheet_mismatches":
        x, y = item["pos"]
        loc = f"Room {item['room_id']} ({x},{y})"
        msg = (
            f"{item['sprite_id']} ({item['sprite_name']}) needs slot {item['required_slot']} "
            f"{'/'.join(item['expected_sheets'])}, loaded {item['loaded_sheet']}"
        )
        key = (
            f"dungeon_sheet_mismatches:{item['room_id']}:pos={x},{y}:"
            f"spr={item['sprite_id']}:slot={item['required_slot']}:loaded={item['loaded_sheet']}"
        )
        return (key, "dungeon", "ERROR", loc, msg)
    if category == "dungeon_unmapped_sprites":
        x, y = item["pos"]
        loc = f"Room {item['room_id']} ({x},{y})"
        msg = f"unmapped sprite {item['sprite_id']} ({item['sprite_name']})"
        key = f"dungeon_unmapped_sprites:{item['room_id']}:pos={x},{y}:spr={item['sprite_id']}"
        return (key, "dungeon", "ERROR", loc, msg)
    if category == "dungeon_runtime_vram_collisions":
        loc = f"Room {item['room_id']} slot{item['colliding_slot']}"
        msg = (
            f"{item['writer']} overwrites {item['victim_sprite_id']} ({item['victim_sprite_name']}) "
            f"with {item['overwritten_with']}"
        )
        key = (
            f"dungeon_runtime_vram_collisions:{item['room_id']}:writer={item['writer']}:"
            f"victim={item['victim_sprite_id']}:slot={item['colliding_slot']}:ow={item['overwritten_with']}"
        )
        return (key, "dungeon", "ERROR", loc, msg)
    raise ValueError(f"unsupported ratchet category: {category!r}")


RATCHET_CATEGORIES: tuple[str, ...] = (
    "ow_palette_oob",
    "ow_invalid_sheet_fmt",
    "ow_sheet_mismatches",
    "ow_unmapped_sprites",
    "ow_runtime_vram_collisions",
    "ow_water_terrain",
    "ow_phase_palette_parity",
    "weather_swap_unbacked",
    "dungeon_invalid_sheet_fmt",
    "dungeon_sheet_mismatches",
    "dungeon_unmapped_sprites",
    "dungeon_runtime_vram_collisions",
)


def extract_ratchet_findings(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten all OW (192 maps x 3 phases) and dungeon findings into unique-keyed ratchet records."""
    staged: list[tuple[str, str, str, str, str, str]] = []
    for category in RATCHET_CATEGORIES:
        for item in report.get(category, []) or []:
            base_key, scope, severity, loc, msg = _raw_ratchet_record(category, item)
            staged.append((base_key, severity, category, scope, loc, msg))

    staged.sort(key=lambda t: (t[0], t[1], t[4], t[5]))
    seen_counts: dict[str, int] = {}
    out: list[dict[str, Any]] = []
    for base_key, severity, category, scope, loc, msg in staged:
        cnt = seen_counts.get(base_key, 0) + 1
        seen_counts[base_key] = cnt
        unique_key = base_key if cnt == 1 else f"{base_key}#{cnt}"
        out.append({
            "finding_key": unique_key,
            "category": category,
            "scope": scope,
            "severity": severity,
            "location": loc,
            "message": msg,
        })
    return out


def validate_baseline_doc(doc: Any) -> dict[str, Any]:
    """Validate an oracle.sprite_sheet_baseline.v1 JSON document."""
    if not isinstance(doc, dict):
        raise ValueError("baseline JSON must be an object")
    if doc.get("schema") != SPRITE_BASELINE_SCHEMA:
        raise ValueError(
            f"baseline schema mismatch: expected {SPRITE_BASELINE_SCHEMA!r}, got {doc.get('schema')!r}"
        )
    findings = doc.get("findings")
    if not isinstance(findings, list):
        raise ValueError("baseline 'findings' must be a list")
    for idx, item in enumerate(findings):
        if not isinstance(item, dict) or not isinstance(item.get("finding_key"), str) or not item["finding_key"]:
            raise ValueError(f"baseline findings[{idx}] missing valid 'finding_key'")
        if item.get("severity") not in ("ERROR", "WARN"):
            raise ValueError(f"baseline findings[{idx}] invalid severity {item.get('severity')!r}")
    if "registry_disagreements" in doc and not isinstance(doc["registry_disagreements"], list):
        raise ValueError("baseline 'registry_disagreements' must be a list")
    return doc


def load_baseline_document(path: Path) -> dict[str, Any]:
    return validate_baseline_doc(json.loads(path.read_text(encoding="utf-8")))


def build_baseline_document(
    report: dict[str, Any],
    *,
    rom_sha256: str = "",
    registry_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    findings = extract_ratchet_findings(report)
    err_cnt = sum(1 for f in findings if f["severity"] == "ERROR")
    warn_cnt = sum(1 for f in findings if f["severity"] == "WARN")
    doc: dict[str, Any] = {
        "schema": SPRITE_BASELINE_SCHEMA,
        "rom_sha256": rom_sha256,
        "overworld_maps_scanned": report["overworld_maps_scanned"],
        "overworld_phases_per_map": 3,
        "dungeon_rooms_scanned": report["dungeon_rooms_scanned"],
        "dungeon_room_capacity": report["dungeon_room_capacity"],
        "total_findings": len(findings),
        "error_count": err_cnt,
        "warn_count": warn_cnt,
        "summary": dict(report["summary"]),
        "findings": findings,
    }
    if registry_result is not None:
        doc["registry_disagreement_count"] = registry_result["disagreement_count"]
        doc["registry_disagreements"] = list(registry_result["disagreements"])
    return doc


def classify_ratchet_findings(
    findings: list[dict[str, Any]],
    baseline_doc: dict[str, Any] | None,
) -> dict[str, Any]:
    ordered = sorted(findings, key=lambda item: (item["finding_key"], item["severity"]))
    if baseline_doc is None:
        new_findings = list(ordered)
        baselined_findings: list[dict[str, Any]] = []
        resolved_findings: list[dict[str, Any]] = []
    else:
        validate_baseline_doc(baseline_doc)
        prev = baseline_doc["findings"]
        known = {item["finding_key"] for item in prev}
        have = {item["finding_key"] for item in ordered}
        new_findings = [item for item in ordered if item["finding_key"] not in known]
        baselined_findings = [item for item in ordered if item["finding_key"] in known]
        resolved_findings = [item for item in prev if item["finding_key"] not in have]

    return {
        "findings": ordered,
        "new_findings": new_findings,
        "baselined_findings": baselined_findings,
        "resolved_findings": resolved_findings,
        "new_error_count": sum(1 for f in new_findings if f["severity"] == "ERROR"),
        "new_warn_count": sum(1 for f in new_findings if f["severity"] == "WARN"),
    }


def ratchet_exit_code(classified: dict[str, Any], *, strict: bool = False) -> int:
    if classified["new_error_count"] > 0:
        return 1
    if strict and classified["new_warn_count"] > 0:
        return 1
    return 0


def format_ratchet_summary(classified: dict[str, Any]) -> str:
    lines = [
        (
            f"[ratchet] total={len(classified['findings'])} | "
            f"new={len(classified['new_findings'])} "
            f"(ERROR={classified['new_error_count']}, WARN={classified['new_warn_count']}) "
            f"baselined={len(classified['baselined_findings'])} "
            f"resolved={len(classified['resolved_findings'])}"
        )
    ]
    for item in classified["new_findings"][:40]:
        lines.append(
            f"  [NEW {item['severity']:5s}] {item['category']} {item['location']}: {item['message']}"
        )
    if len(classified["new_findings"]) > 40:
        lines.append(f"  ... {len(classified['new_findings']) - 40} additional new findings")
    return "\n".join(lines)


_AVOID_PAREN_RE = re.compile(r"\([^)]*\bavoid\b[^)]*\)", re.IGNORECASE)
_ZERO_CONFLICT_SLOT_RE = re.compile(r"\b0\s+(?:OW|UW)\s+Slot[- ]\d\b", re.IGNORECASE)
_NON_VRAM_SLOT_PREFIX_RE = re.compile(
    r"\b(?:"
    r"\d+[- ]+OAM|OAM|parent|reward|story/reward|ancilla|follower|"
    r"item|save|timer|child|spawn|free|sprite|table|palette|hook|body"
    r")\s+slots?(?:\s+[0-3])?\b",
    re.IGNORECASE,
)
_SLOT_PARITY_RE = re.compile(r"\bslot\s+parity\b", re.IGNORECASE)
_VRAM_SLOT_RANGE_RE = re.compile(
    r"\b(?:VRAM\s+|NMI\s+|dynamic\s+)?slots?\s+([0-3])\s*(?:[-/]|\s+or\s+|\s+to\s+)\s*([0-3])\b",
    re.IGNORECASE,
)
_VRAM_SLOT_SINGLE_RE = re.compile(
    r"\b(?:VRAM\s+|NMI\s+|dynamic\s+|LW\s+|DW\s+|UW\s+|OW\s+)?slot\s+([0-3])\b",
    re.IGNORECASE,
)
_PAGE1_ADDR_RANGE_RE = re.compile(
    r"(?<![0-9A-Fa-f])\$(5[0-9A-Fa-f]{3})\s*[-]\s*\$(5[0-9A-Fa-f]{3})(?![0-9A-Fa-f])"
)
_PAGE1_ADDR_SINGLE_RE = re.compile(
    r"(?<![0-9A-Fa-f])\$(5[0-9A-Fa-f]{3})(?![0-9A-Fa-f])"
)


def extract_registry_slot_hints(text: str) -> set[int]:
    """Extract explicit Page 1 VRAM slot hints (0..3) from Sprites/registry.csv notes."""
    if not text:
        return set()
    cleaned = _AVOID_PAREN_RE.sub(" ", text)
    cleaned = _ZERO_CONFLICT_SLOT_RE.sub(" ", cleaned)
    cleaned = _NON_VRAM_SLOT_PREFIX_RE.sub(" ", cleaned)
    cleaned = _SLOT_PARITY_RE.sub(" ", cleaned)

    has_addr_range = bool(_PAGE1_ADDR_RANGE_RE.search(cleaned))
    slots: set[int] = set()

    # Explicit VRAM word ranges ($5000-$53FF=0, $5400-$57FF=1, $5800-$5BFF=2, $5C00-$5FFF=3)
    # take precedence when paired with a prose label like 'VRAM Slots 2-3 ($5800-$5BFF)',
    # while both prose and address ranges union cleanly so any claimed slot is checked.
    for m in _PAGE1_ADDR_RANGE_RE.finditer(cleaned):
        lo = int(m.group(1), 16)
        hi = int(m.group(2), 16)
        if lo > hi:
            lo, hi = hi, lo
        for sl in range(4):
            sl_lo = 0x5000 + sl * 0x400
            sl_hi = sl_lo + 0x400
            if lo < sl_hi and hi >= sl_lo:
                slots.add(sl)

    cleaned_no_ranges = _PAGE1_ADDR_RANGE_RE.sub(" ", cleaned) if has_addr_range else cleaned
    for m in _PAGE1_ADDR_SINGLE_RE.finditer(cleaned_no_ranges):
        addr = int(m.group(1), 16)
        sl = (addr - 0x5000) >> 10
        if 0 <= sl <= 3:
            slots.add(sl)

    for m in _VRAM_SLOT_RANGE_RE.finditer(cleaned):
        a, b = int(m.group(1)), int(m.group(2))
        if a > b:
            a, b = b, a
        slots.update(range(a, b + 1))

    for m in _VRAM_SLOT_SINGLE_RE.finditer(cleaned):
        slots.add(int(m.group(1)))

    return slots


def declared_slots_for_sprite_entry(entry: dict[str, Any]) -> set[int]:
    """Return all active Page 1 VRAM slots (0..3) declared for a sprite_requirements.json entry."""
    slots: set[int] = set()
    if entry.get("slot") is not None:
        slots.add(int(entry["slot"]))
    if entry.get("alt_slot") is not None:
        slots.add(int(entry["alt_slot"]["slot"]))
    for ov in entry.get("overrides", []) or []:
        if ov.get("slot") is not None:
            slots.add(int(ov["slot"]))
        if ov.get("alt_slot") is not None:
            slots.add(int(ov["alt_slot"]["slot"]))
        ov_dv = ov.get("dynamic_vram")
        if isinstance(ov_dv, dict):
            for sl in ov_dv.get("vram_slots", []) or []:
                slots.add(int(sl))
    dv = entry.get("dynamic_vram")
    if isinstance(dv, dict):
        for sl in dv.get("vram_slots", []) or []:
            slots.add(int(sl))
    return slots


def check_registry_slot_consistency(
    requirements_doc: dict[str, Any] | None = None,
    registry_csv_path: Path | None = None,
) -> dict[str, Any]:
    """Compare Data/qa/sprite_requirements.json slots against Sprites/registry.csv slot hints.

    Read-only reporter: never auto-resolves or edits either source.
    """
    doc = validate_sprite_requirements_doc(requirements_doc) if requirements_doc is not None else (
        SPRITE_REQUIREMENTS_DOC if SPRITE_REQUIREMENTS_DOC else load_sprite_requirements()
    )
    by_id: dict[int, dict[str, Any]] = {
        _parse_hex_int(e["id"], "sprites.id", lo=0x00, hi=0xF2): e for e in doc["sprites"]
    }
    csv_path = registry_csv_path if registry_csv_path is not None else DEFAULT_SPRITE_REGISTRY_CSV_PATH
    with csv_path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    hinted_rows = 0
    disagreements: list[dict[str, Any]] = []
    seen_keys: dict[str, int] = {}

    for row_idx, row in enumerate(rows, start=2):
        raw_id = (row.get("id") or "").strip()
        if not raw_id:
            continue
        sid = _parse_hex_int(raw_id, f"registry.csv:{row_idx}.id", lo=0x00, hi=0xFF)
        csv_name = (row.get("name") or "").strip()
        subtype = (row.get("subtype") or "").strip()
        pn = (row.get("placement_notes") or "").strip()
        nt = (row.get("notes") or "").strip()
        hinted = extract_registry_slot_hints(pn) | extract_registry_slot_hints(nt)
        if hinted:
            hinted_rows += 1

        entry = by_id.get(sid)
        if entry is None:
            if sid <= 0xF2:
                base_k = f"registry:0x{sid:02X}:sub={subtype}:name={csv_name}:missing_in_requirements"
                cnt = seen_keys.get(base_k, 0) + 1
                seen_keys[base_k] = cnt
                dkey = base_k if cnt == 1 else f"{base_k}#{cnt}"
                disagreements.append({
                    "disagreement_key": dkey,
                    "kind": "missing_in_requirements",
                    "csv_line": row_idx,
                    "id": f"0x{sid:02X}",
                    "subtype": subtype,
                    "csv_name": csv_name,
                    "json_name": None,
                    "json_kind": None,
                    "hinted_slots": sorted(hinted),
                    "declared_slots": [],
                    "unbacked_hinted_slots": sorted(hinted),
                    "placement_notes": pn,
                    "notes": nt,
                })
            continue

        if not hinted:
            continue

        declared = declared_slots_for_sprite_entry(entry)
        unbacked = sorted(hinted - declared)
        if unbacked:
            h_str = ",".join(str(x) for x in sorted(hinted))
            d_str = ",".join(str(x) for x in sorted(declared)) or "none"
            base_k = f"registry:0x{sid:02X}:sub={subtype}:name={csv_name}:hinted={h_str}:declared={d_str}"
            cnt = seen_keys.get(base_k, 0) + 1
            seen_keys[base_k] = cnt
            dkey = base_k if cnt == 1 else f"{base_k}#{cnt}"
            disagreements.append({
                "disagreement_key": dkey,
                "kind": "slot_hint_mismatch",
                "csv_line": row_idx,
                "id": f"0x{sid:02X}",
                "subtype": subtype,
                "csv_name": csv_name,
                "json_name": entry["name"],
                "json_kind": entry.get("kind", "static_sheet"),
                "hinted_slots": sorted(hinted),
                "declared_slots": sorted(declared),
                "unbacked_hinted_slots": unbacked,
                "placement_notes": pn,
                "notes": nt,
            })

    return {
        "schema": SPRITE_REGISTRY_CONSISTENCY_SCHEMA,
        "registry_csv": str(csv_path),
        "rows_scanned": len(rows),
        "rows_with_slot_hints": hinted_rows,
        "disagreement_count": len(disagreements),
        "disagreements_by_sprite_count": len({d["id"] for d in disagreements}),
        "disagreements": disagreements,
    }


def classify_registry_disagreements(
    disagreements: list[dict[str, Any]],
    baseline_doc: dict[str, Any] | None,
) -> dict[str, Any]:
    ordered = sorted(disagreements, key=lambda d: d["disagreement_key"])
    if baseline_doc is None or "registry_disagreements" not in baseline_doc:
        return {
            "disagreements": ordered,
            "new_disagreements": list(ordered),
            "baselined_disagreements": [],
            "resolved_disagreements": [],
        }
    prev = baseline_doc.get("registry_disagreements", [])
    known = {d["disagreement_key"] for d in prev if isinstance(d, dict) and "disagreement_key" in d}
    have = {d["disagreement_key"] for d in ordered}
    return {
        "disagreements": ordered,
        "new_disagreements": [d for d in ordered if d["disagreement_key"] not in known],
        "baselined_disagreements": [d for d in ordered if d["disagreement_key"] in known],
        "resolved_disagreements": [d for d in prev if isinstance(d, dict) and d.get("disagreement_key") not in have],
    }


def format_registry_consistency(
    result: dict[str, Any],
    *,
    classified: dict[str, Any] | None = None,
) -> str:
    lines = [
        (
            f"[registry] scanned {result['rows_scanned']} rows "
            f"({result['rows_with_slot_hints']} with VRAM slot hints): "
            f"{result['disagreement_count']} disagreements across "
            f"{result['disagreements_by_sprite_count']} sprites"
        )
    ]
    if classified is not None:
        lines.append(
            f"[registry-ratchet] new={len(classified['new_disagreements'])} "
            f"baselined={len(classified['baselined_disagreements'])} "
            f"resolved={len(classified['resolved_disagreements'])}"
        )
        to_show = classified["new_disagreements"]
    else:
        to_show = result["disagreements"]
    for d in to_show:
        sub_s = f" sub={d['subtype']}" if d["subtype"] else ""
        lines.append(
            f"  [REGISTRY] line {d['csv_line']} {d['id']}{sub_s} {d['csv_name']} vs "
            f"JSON {d['json_name']} ({d['json_kind']}): "
            f"CSV hints slot(s) {d['hinted_slots']}, JSON declares {d['declared_slots']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--rom", type=Path, help="Read-only path to SFC/SMC ROM")
    ap.add_argument(
        "--requirements",
        type=Path,
        help="Optional override path for Data/qa/sprite_requirements.json",
    )
    ap.add_argument(
        "--baseline",
        type=Path,
        help="Baseline JSON snapshot (Tests/baselines/sprite_sheet/baseline.json) for ratchet gating",
    )
    ap.add_argument(
        "--write-baseline",
        type=Path,
        help="Write baseline JSON snapshot covering overworld (192 maps x 3 phases) and dungeon",
    )
    ap.add_argument(
        "--check-registry",
        action="store_true",
        help="Check Data/qa/sprite_requirements.json against Sprites/registry.csv slot hints",
    )
    ap.add_argument(
        "--registry-csv",
        type=Path,
        help="Optional override path for Sprites/registry.csv",
    )
    ap.add_argument(
        "--out-registry-json",
        type=Path,
        help="Write JSON report for --check-registry",
    )
    ap.add_argument("--check-dungeon-art", action="store_true",
                    help="print affected dungeon rooms and exit 1 for sheet or runtime VRAM conflicts")
    ap.add_argument("--emit-sheet-catalog", action="store_true", help="write z3ed ROM-bound scene/slot JSON to stdout")
    ap.add_argument("--out-json", type=Path, help="write full JSON audit report")
    ap.add_argument("--out-md", type=Path, help="write Markdown audit report")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any error finding exists")
    args = ap.parse_args(argv)

    needs_rom = (
        not args.check_registry
        or args.emit_sheet_catalog
        or args.check_dungeon_art
        or args.write_baseline is not None
        or args.out_json is not None
        or args.out_md is not None
    )
    if args.rom is None and needs_rom:
        ap.error("the following arguments are required: --rom")

    prev_doc = dict(SPRITE_REQUIREMENTS_DOC) if args.requirements is not None else None
    try:
        if args.requirements is not None:
            active_req_doc = load_sprite_requirements(args.requirements)
            apply_sprite_requirements(active_req_doc)
        else:
            active_req_doc = SPRITE_REQUIREMENTS_DOC

        baseline_doc = load_baseline_document(args.baseline) if args.baseline is not None else None

        rom_rc = 0
        if args.rom is not None:
            rom = args.rom.read_bytes()
            rom_sha = hashlib.sha256(rom).hexdigest()
            if args.emit_sheet_catalog:
                scenes: list[dict[str, Any]] = []
                report = scan_rom_sprite_compat(rom, catalog=scenes)
                for scope, prefix, area_key in (("ow", "ow", "map_id"), ("dungeon", "dungeon", "room_id")):
                    by_scene = {(s["area"], s["phase"]): s for s in scenes if s["scope"] == scope}
                    for check in ("invalid_sheet_fmt", "runtime_vram_collisions"):
                        for finding in report[f"{prefix}_{check}"]:
                            key = int(finding[area_key], 16), finding.get("phase", -1)
                            by_scene[key].setdefault("findings", []).append({"check": check, **finding})
                print(json.dumps({"schema": "oracle.sprite_sheet_evidence.v1",
                                  "rom_sha256": rom_sha,
                                  "room_capacity": report["dungeon_room_capacity"],
                                  "map_capacity": report["overworld_maps_scanned"],
                                  "unreadable_room_headers": report["dungeon_room_headers_unreadable"],
                                  "scenes": scenes}, separators=(",", ":")))
                return 0

            report = scan_rom_sprite_compat(rom)

            if args.out_json:
                args.out_json.parent.mkdir(parents=True, exist_ok=True)
                args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            if args.out_md:
                args.out_md.parent.mkdir(parents=True, exist_ok=True)
                args.out_md.write_text(format_markdown(report), encoding="utf-8")

            if args.write_baseline:
                reg_for_baseline = None
                reg_csv_target = args.registry_csv if args.registry_csv is not None else DEFAULT_SPRITE_REGISTRY_CSV_PATH
                if reg_csv_target.is_file():
                    reg_for_baseline = check_registry_slot_consistency(
                        active_req_doc, registry_csv_path=reg_csv_target
                    )
                snap = build_baseline_document(
                    report, rom_sha256=rom_sha, registry_result=reg_for_baseline
                )
                args.write_baseline.parent.mkdir(parents=True, exist_ok=True)
                args.write_baseline.write_text(json.dumps(snap, indent=2) + "\n", encoding="utf-8")

            if args.check_dungeon_art:
                return report_dungeon_art(report)

            s = report["summary"]
            print(
                f"[*] Scanned {report['overworld_maps_scanned']} OW maps (3 phases) + "
                f"{report['dungeon_rooms_scanned']} dungeon rooms:"
            )
            print(f"    OW sprite palette OOB (>= $14) : {s['ow_palette_oob']}")
            print(f"    OW invalid sprite sheet format : {s['ow_invalid_sheet_fmt']}")
            print(f"    OW sprite-sheet mismatches     : {s['ow_sheet_mismatches']}")
            print(f"    OW unmapped sprites            : {s['ow_unmapped_sprites']}")
            print(f"    OW runtime VRAM collisions     : {s['ow_runtime_vram_collisions']}")
            print(f"    OW water enemies on dry land   : {s['ow_water_terrain_errors']} errors, {s['ow_water_terrain_warns']} warns")
            print(f"    OW day/night/peace pal parity  : {s['ow_phase_palette_parity_warns']} warns")
            print(f"    Dungeon invalid sheet format   : {s['dungeon_invalid_sheet_fmt']}")
            print(f"    Dungeon sprite-sheet mismatches: {s['dungeon_sheet_mismatches']}")
            print(f"    Dungeon unmapped sprites       : {s['dungeon_unmapped_sprites']}")
            print(f"    Dungeon runtime VRAM collisions: {s['dungeon_runtime_vram_collisions']}")
            print(f"    Weather swaps unbacked         : {s['weather_swap_unbacked']}")

            if baseline_doc is not None:
                classified = classify_ratchet_findings(extract_ratchet_findings(report), baseline_doc)
                print(format_ratchet_summary(classified))
                rom_rc = ratchet_exit_code(classified, strict=args.strict)
            elif args.strict:
                errs = (
                    s["ow_palette_oob"]
                    + s["ow_invalid_sheet_fmt"]
                    + s["ow_sheet_mismatches"]
                    + s["ow_unmapped_sprites"]
                    + s["ow_runtime_vram_collisions"]
                    + s["ow_water_terrain_errors"]
                    + s["dungeon_invalid_sheet_fmt"]
                    + s["dungeon_sheet_mismatches"]
                    + s["dungeon_unmapped_sprites"]
                    + s["dungeon_runtime_vram_collisions"]
                    + s["weather_swap_unbacked"]
                )
                rom_rc = 1 if errs else 0

        reg_rc = 0
        if args.check_registry:
            reg_result = check_registry_slot_consistency(
                active_req_doc, registry_csv_path=args.registry_csv
            )
            if args.out_registry_json is not None:
                args.out_registry_json.parent.mkdir(parents=True, exist_ok=True)
                args.out_registry_json.write_text(
                    json.dumps(reg_result, indent=2) + "\n", encoding="utf-8"
                )
            if baseline_doc is not None and "registry_disagreements" in baseline_doc:
                reg_classified = classify_registry_disagreements(
                    reg_result["disagreements"], baseline_doc
                )
                print(format_registry_consistency(reg_result, classified=reg_classified))
                reg_rc = 1 if reg_classified["new_disagreements"] else 0
            else:
                print(format_registry_consistency(reg_result))
                if args.strict and reg_result["disagreement_count"] > 0:
                    reg_rc = 1

        return 1 if (rom_rc or reg_rc) else 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"check_sprite_sheet_compat: {exc}", file=sys.stderr)
        return 2
    finally:
        if prev_doc is not None:
            apply_sprite_requirements(prev_doc)


if __name__ == "__main__":
    sys.exit(main())
