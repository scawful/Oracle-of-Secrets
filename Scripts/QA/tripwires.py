#!/usr/bin/env python3
"""Runtime per-frame tripwires for Oracle of Secrets LakeSnes QA runs.

Detects engine crashes, wild execution, SPC hangs, OAM buffer overflows,
unexpected BGSET1 ($0AA1) or layer ($EE) mutations, and sudden HP drops.
Opt-in rules (all off by default):
  - `stuck` (Link frozen in play while the pad pushes every direction)
  - `black_screen` (forced blank / zero brightness held too long)
  - `lag_streak` (consecutive game-loop lag frames in gameplay-family modules)
  - `offscreen_oam` (non-parked OAM outside 0..255 x 24..216 in settled play)
  - `sprite_sheet_mismatch` (newly spawned sprite's required Page-1 sheet missing
    from VRAM, reusing Scripts/QA/scene_check.py slot matching)
On the first hit, stops execution cleanly, saves an emulator state, dumps
the recent 24-bit PC trail + 128 KiB WRAM snapshot, and reports the named
tripwire.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PLAYABLE_MODULES = frozenset((0x07, 0x09, 0x0B))
# Gameplay-family modules (matches Scripts/Lua/tripwires.lua L328):
# playable (0x07/0x09/0x0B), load modules (0x06/0x08/0x0A), menu/interface
# (0x0E), spotlight/fall/mirror transitions (0x0F/0x10/0x11/0x15).
GAMEPLAY_FAMILY_MODULES = frozenset((0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0E, 0x0F, 0x10, 0x11, 0x15))
SPRITE_LOAD_MODULES = frozenset((0x06, 0x08, 0x0A))
# Link $7E005D states (Core/ram.asm:330 LINKDO, usdasm/bank_07.asm:72-87) that
# legitimately change $7E00EE while settled:
#   0x01 LinkState_Pits (pit/hole fall & landing; bank_07.asm:74, 4193-4361)
#   0x0B..0x0E LinkState_Hopping{South,Horizontally,DiagonallyUp,DiagonallyDown}OW
#              (OW ledge jumps & cliff-to-hole drops set $EE=$02 on takeoff and
#              STZ $EE on landing; bank_07.asm:84-87, 1967, 2052, 2216, 2698, 2987, 15243)
PIT_OR_LEDGE_LINK_STATES = frozenset((0x01, 0x0B, 0x0C, 0x0D, 0x0E))

# WRAM addresses checked per frame
WRAM_MODULE = 0x7E0010
WRAM_SUB = 0x7E0011
WRAM_FRAME_1A = 0x7E001A
WRAM_INDOORS = 0x7E001B
WRAM_TACT_STAIR = 0x7E0058
WRAM_FALL_STATE = 0x7E005B
WRAM_LINK_STATE = 0x7E005D
WRAM_HDOOR = 0x7E0062
WRAM_AREA = 0x7E008A
WRAM_ROOM = 0x7E00A0
WRAM_LAYER_EE = 0x7E00EE
WRAM_TACT_AUTO_STAIR = 0x7E02C0
WRAM_STAIR_STEP = 0x7E0464
WRAM_BGSET1 = 0x7E0AA1
WRAM_SPRSET1 = 0x7E0AA3
WRAM_SPR_STATE = 0x7E0DD0
WRAM_SPR_ID = 0x7E0E20
WRAM_LINK_Y = 0x7E0020
WRAM_LINK_X = 0x7E0022
WRAM_MSG_SUB = 0x7E1CD8
SRAM_MAX_HP = 0x7EF36C
SRAM_CUR_HP = 0x7EF36D
SRAM_GAME_STATE = 0x7EF3C5

# Vanilla ALTTP SPC handshake spin loop ($00:8891-$00:8894, FastROM mirror $80:8891-$80:8894)
SPC_HANDSHAKE_START = 0x008891
SPC_HANDSHAKE_END = 0x008894

# Vanilla ALTTP cold-boot WRAM zero loop ($00:87CB-$00:87E5, FastROM mirror $80:87CB-$80:87E5).
# Zeroes $0000-$1FFF in 8 x 1 KiB stripes (`STA $0800,X` at $00:87D1 writes $0BFE..$0802),
# which intentionally sweeps across the OAM buffer boundary during cold boot.
COLD_BOOT_WRAM_CLEAR_START = 0x0087CB
COLD_BOOT_WRAM_CLEAR_END = 0x0087E5

# Canonical tripwire names
TRIPWIRE_MODULE_ZERO = "module_zero"
TRIPWIRE_PC_OUT_OF_RANGE = "pc_out_of_range"
TRIPWIRE_SPC_HANDSHAKE_HANG = "spc_handshake_hang"
TRIPWIRE_AA1_CHANGED = "aa1_changed"
TRIPWIRE_OAM_OVERFLOW = "oam_overflow"
TRIPWIRE_OAM_ALLOC_OVERRUN = "oam_alloc_overrun"
TRIPWIRE_OAM_ALLOC_OVERLAP = "oam_alloc_overlap"
# Counted in the run summary, not a hit: the vanilla kill-frame write (see
# gauntlet_shim.c kill_frame_match and TripwireConfig.oam_kill_frame_strict).
OAM_KILL_FRAME_OVERRUN = "oam_kill_frame_overrun"
# Counted in the run summary, not a hit: the vanilla absorbable shadow write (F6c; see
# gauntlet_shim.c absorb_shadow_match and TripwireConfig.oam_absorb_shadow_strict).
OAM_ABSORB_SHADOW_OVERRUN = "oam_absorb_shadow_overrun"
# Counted in the run summary, not a hit: the vanilla Save & Quit return to the title
# module (see TripwireMonitor._is_save_and_quit_return).
SAVE_AND_QUIT_RETURN = "save_and_quit_return"
# Vanilla Save & Quit reaches module $00 only through GameOver_SaveAndQuit ($09F604),
# whose JSL InitializeTriforceIntro ($0CF0E2) does STZ $10 / LDA #$0A : STA $11
# ($0CF10C-$0CF110). Two callers lead there via GameOver_FadeAndRevive with $B0 = 1:
#   - pause menu: Module0E_0B_SaveMenu ($00FA2B) sets $10 = $17, $11 = $01;
#     Module17_01 ($09F7B1) counts $13 down, sets $B0 = 1, JMPs FadeAndRevive.
#   - Game Over menu: Module12 sub $09 GameOver_SaveAndOrContinue ($09F4C1) falls
#     into FadeAndRevive with the chosen $B0; $B0 = 1 branches at $09F5A9.
SAVE_AND_QUIT_TITLE_SUB = 0x0A
SAVE_AND_QUIT_MODULE = 0x17
GAME_OVER_MODULE = 0x12
GAME_OVER_CHOICE_SUB = 0x09
# Vanilla SpriteDraw_Shadow ($06DC64) through its RTS ($06DCCE).
SHADOW_ROUTINE_START = 0x06DC64
SHADOW_ROUTINE_END = 0x06DCCE
TRIPWIRE_EE_UNEXPECTED_CHANGE = "ee_unexpected_change"
TRIPWIRE_HP_DROP = "hp_drop"
TRIPWIRE_STUCK = "stuck"
TRIPWIRE_BLACK_SCREEN = "black_screen"
TRIPWIRE_LAG_STREAK = "lag_streak"
TRIPWIRE_OFFSCREEN_OAM = "offscreen_oam"
TRIPWIRE_SPRITE_SHEET_MISMATCH = "sprite_sheet_mismatch"

# Controller direction bits (lakesnes BUTTON_BITS: UP=4, DOWN=5, LEFT=6, RIGHT=7).
DIRECTION_BITS = {"UP": 1 << 4, "DOWN": 1 << 5, "LEFT": 1 << 6, "RIGHT": 1 << 7}

# Modules where a dark screen is part of normal flow (title/intro, attract demo,
# ending). Every other module must light the screen within the limit.
BLACK_SCREEN_EXEMPT_MODULES = frozenset((0x00, 0x14, 0x1A))

# Off-screen OAM defaults (matches L328 Scripts/Lua/tripwires.lua & AGENTS.md rule 4).
OAM_DEFAULT_X_MIN = 0
OAM_DEFAULT_X_MAX = 255
OAM_DEFAULT_Y_MIN = 24
OAM_DEFAULT_Y_MAX = 216
OAM_PARKED_Y_MIN = 0xE0          # ALTTP hides unused OAM slots at Y >= $E0 (usually $F0)
OAM_LEFT_WRAP_X_MIN = -16        # 9-bit signed X in -16..-1 (x9 496..511): left-edge partial clip

# Sprite-sheet mismatch constants (ALTTP sprite table + Data/qa/sprite_requirements.json).
SPRITE_SLOT_COUNT = 16
SPRITE_STATE_INIT = 0x08         # $7E0DD0: 0x08=init, 0x09=active, 0x0A=carried, 0x0B=frozen; <0x08=dead/poof/pit
SPRITE_CUSTOM_SLOT_MIN_NONBLANK = 16  # matches Scripts/QA/scene_check.py custom_slot threshold
SPRITE_BLOCKSET_PC = 0x005B57    # SheetsTable_AA3 ($00:DB57)
SPRITE_REQUIREMENTS_SCHEMA = "oracle.sprite_requirements.v1"
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SPRITE_REQUIREMENTS_PATH = REPO_ROOT / "Data" / "qa" / "sprite_requirements.json"
_DEFAULT_SEA_ZORA_CAST_OW_AREAS = frozenset((0xA6,))


def is_known_code_pc(
    pc24: int,
    *,
    rom_bank_count: int = 64,
    extra_ranges: tuple[tuple[int, int], ...] = (),
) -> bool:
    """Return True if 24-bit SNES address lies in a known LoROM code range."""
    pc24 &= 0xFFFFFF
    for start, end in extra_ranges:
        if start <= pc24 <= end:
            return True
    bank = (pc24 >> 16) & 0xFF
    addr = pc24 & 0xFFFF
    if bank in (0x7E, 0x7F):
        return False
    if addr < 0x8000:
        return False
    lo_bank = bank & 0x7F
    if rom_bank_count > 0 and lo_bank >= rom_bank_count:
        return False
    return True


def is_spc_handshake_pc(pc24: int) -> bool:
    """Return True if PC is inside the vanilla SPC handshake spin ($00/$80:8891-8894)."""
    masked = pc24 & 0x7FFFFF
    return SPC_HANDSHAKE_START <= masked <= SPC_HANDSHAKE_END


def is_cold_boot_wram_clear_pc(pc24: int) -> bool:
    """Return True if PC is inside vanilla ALTTP's cold-boot WRAM zero loop ($00/$80:87CB-87E5)."""
    masked = pc24 & 0x7FFFFF
    return COLD_BOOT_WRAM_CLEAR_START <= masked <= COLD_BOOT_WRAM_CLEAR_END


def decode_oam_buffer(oam_bytes: bytes) -> list[dict[str, Any]]:
    """Decode a raw 544-byte SNES OAM buffer (512 low + 32 high) into entry dicts."""
    if len(oam_bytes) < 544:
        raise ValueError(f"Expected at least 544 bytes of OAM data, got {len(oam_bytes)}")
    entries: list[dict[str, Any]] = []
    for i in range(128):
        base = i * 4
        x_lo = oam_bytes[base]
        y = oam_bytes[base + 1]
        tile = oam_bytes[base + 2]
        props = oam_bytes[base + 3]
        hi_byte = oam_bytes[512 + (i >> 2)]
        hi_bits = (hi_byte >> ((i & 3) * 2)) & 0x03
        x_msb = hi_bits & 0x01
        large = bool(hi_bits & 0x02)
        x9 = x_lo | (x_msb << 8)
        entries.append({
            "slot": i,
            "x": x9 - 512 if x9 >= 256 else x9,
            "x9": x9,
            "y": y,
            "tile": tile,
            "props": props,
            "large": large,
        })
    return entries


def _normalize_oam_entry(entry: Any, fallback_slot: int) -> dict[str, Any]:
    """Normalize an OamEntry object or dict to canonical {slot, x, x9, y, tile, large}."""
    if isinstance(entry, dict):
        slot = int(entry.get("slot", entry.get("index", fallback_slot)))
        y = int(entry["y"]) & 0xFF
        x9_raw = entry.get("x9")
        x9 = (int(x9_raw) if x9_raw is not None else int(entry["x"])) & 0x1FF
        tile = int(entry.get("tile", 0)) & 0xFF
        large = bool(entry.get("large", False))
    else:
        slot = int(getattr(entry, "index", getattr(entry, "slot", fallback_slot)))
        y = int(getattr(entry, "y")) & 0xFF
        x9_raw = getattr(entry, "x9", None)
        x9 = (int(x9_raw) if x9_raw is not None else int(getattr(entry, "x"))) & 0x1FF
        tile = int(getattr(entry, "tile", 0)) & 0xFF
        large = bool(getattr(entry, "large", False))
    return {
        "slot": slot,
        "x": x9 - 512 if x9 >= 256 else x9,
        "x9": x9,
        "y": y,
        "tile": tile,
        "large": large,
    }


def _parse_hex_int(value: Any, field_name: str = "value") -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return int(value)
    if isinstance(value, str):
        s = value.strip()
        if s.startswith(("0x", "0X")):
            return int(s, 16)
        if s.startswith("$"):
            return int(s[1:], 16)
    raise ValueError(f"{field_name}: expected hex string or int, got {value!r}")


def _parse_sheet_frozenset(values: Any, field_name: str) -> frozenset[int]:
    if not isinstance(values, list):
        raise ValueError(f"{field_name}: expected list")
    return frozenset(_parse_hex_int(v, field_name) for v in values)


def _parse_alt_slot_spec(raw_alt: Any, field_name: str) -> tuple[int, frozenset[int]] | None:
    if raw_alt is None:
        return None
    if not isinstance(raw_alt, dict):
        raise ValueError(f"{field_name}: expected object or null")
    return (int(raw_alt["slot"]), _parse_sheet_frozenset(raw_alt["allowed_sheets"], f"{field_name}.allowed_sheets"))


def _load_sea_zora_cast_ow_areas(root: Path = REPO_ROOT) -> frozenset[int]:
    szc_path = root / "Sprites" / "NPCs" / "sea_zora_cast.asm"
    if szc_path.is_file():
        try:
            txt = szc_path.read_text(encoding="utf-8", errors="ignore")
            m_tbl = re.search(r"SeaZoraCast_OwAreaTable:(.*?)SeaZoraCast_OwAreaTableEnd:", txt, re.S)
            if m_tbl:
                areas = frozenset(
                    int(m.group(1), 16)
                    for m in re.finditer(r"db\s+\$([0-9A-Fa-f]{2}),\s*!Sub_SeaZora_", m_tbl.group(1))
                )
                if areas:
                    return areas
        except OSError:
            pass
    return _DEFAULT_SEA_ZORA_CAST_OW_AREAS


class SpriteSheetRequirements:
    """Pure-Python sprite sheet requirement table backed by Data/qa/sprite_requirements.json.

    Falls back to Scripts/Build/check_sprite_sheet_compat.py if the JSON file is absent.
    """

    def __init__(
        self,
        *,
        page0: dict[int, str],
        dynamic_vram: dict[int, str],
        sheet_rules: dict[int, dict[str, Any]],
        overrides: dict[int, list[dict[str, Any]]],
        source: str,
        sea_zora_areas: frozenset[int] = _DEFAULT_SEA_ZORA_CAST_OW_AREAS,
    ):
        self.page0 = page0
        self.dynamic_vram = dynamic_vram
        self.sheet_rules = sheet_rules
        self.overrides = overrides
        self.source = source
        self.sea_zora_areas = sea_zora_areas

    @classmethod
    def from_json_doc(
        cls,
        doc: dict[str, Any],
        *,
        source: str = "inline",
        sea_zora_areas: frozenset[int] | None = None,
    ) -> SpriteSheetRequirements:
        if not isinstance(doc, dict) or doc.get("schema") != SPRITE_REQUIREMENTS_SCHEMA:
            raise ValueError(
                f"Expected schema {SPRITE_REQUIREMENTS_SCHEMA!r}, got {doc.get('schema') if isinstance(doc, dict) else type(doc).__name__!r}"
            )
        sprites = doc.get("sprites")
        if not isinstance(sprites, list):
            raise ValueError("sprite requirements 'sprites' must be a list")

        page0: dict[int, str] = {}
        dynamic_vram: dict[int, str] = {}
        sheet_rules: dict[int, dict[str, Any]] = {}
        overrides: dict[int, list[dict[str, Any]]] = {}

        for idx, entry in enumerate(sprites):
            ctx = f"sprites[{idx}]"
            sid = _parse_hex_int(entry["id"], f"{ctx}.id")
            kind = entry.get("kind", "static_sheet")
            name = str(entry["name"])
            if kind == "page0":
                page0[sid] = name
            elif kind == "dynamic_vram":
                dynamic_vram[sid] = name
            else:
                sheet_rules[sid] = {
                    "name": name,
                    "slot": int(entry["slot"]),
                    "sheets": _parse_sheet_frozenset(entry["allowed_sheets"], f"{ctx}.allowed_sheets"),
                    "scope": str(entry.get("scope", "both")),
                    "alt_slot": _parse_alt_slot_spec(entry.get("alt_slot"), f"{ctx}.alt_slot"),
                }
            raw_ovs = entry.get("overrides") or []
            if raw_ovs:
                compiled_ovs: list[dict[str, Any]] = []
                for oidx, ov in enumerate(raw_ovs):
                    octx = f"{ctx}.overrides[{oidx}]"
                    raw_when = ov["when"]
                    when: dict[str, Any] = {}
                    if "scope" in raw_when:
                        when["scope"] = str(raw_when["scope"])
                    if "context_ids" in raw_when:
                        when["context_ids"] = frozenset(_parse_hex_int(x, f"{octx}.when.context_ids") for x in raw_when["context_ids"])
                    if "context_min" in raw_when:
                        when["context_min"] = _parse_hex_int(raw_when["context_min"], f"{octx}.when.context_min")
                    if "context_max" in raw_when:
                        when["context_max"] = _parse_hex_int(raw_when["context_max"], f"{octx}.when.context_max")
                    if "phases" in raw_when:
                        when["phases"] = frozenset(int(p) for p in raw_when["phases"])
                    if "spr_gfx" in raw_when:
                        when["spr_gfx"] = frozenset(_parse_hex_int(x, f"{octx}.when.spr_gfx") for x in raw_when["spr_gfx"])
                    if "loaded_slot_not_in" in raw_when:
                        lsn = raw_when["loaded_slot_not_in"]
                        when["loaded_slot_not_in"] = (
                            int(lsn["slot"]),
                            _parse_sheet_frozenset(lsn["sheets"], f"{octx}.when.loaded_slot_not_in.sheets"),
                        )
                    if "contract_area" in raw_when:
                        when["contract_area"] = str(raw_when["contract_area"])
                    if "contract_area_set" in raw_when:
                        when["contract_area_set"] = str(raw_when["contract_area_set"])
                    has_exempt = ov.get("exempt") is True
                    has_dyn = ov.get("dynamic_vram") is not None
                    if has_exempt or has_dyn:
                        ov_rec: dict[str, Any] = {"when": when, "exempt": has_exempt}
                        if has_dyn:
                            ov_rec["dynamic_vram"] = True
                        compiled_ovs.append(ov_rec)
                    else:
                        compiled_ovs.append({
                            "when": when,
                            "exempt": False,
                            "name": str(ov["name"]),
                            "slot": int(ov["slot"]),
                            "sheets": _parse_sheet_frozenset(ov["allowed_sheets"], f"{octx}.allowed_sheets"),
                            "alt_slot": _parse_alt_slot_spec(ov.get("alt_slot"), f"{octx}.alt_slot"),
                        })
                overrides[sid] = compiled_ovs

        return cls(
            page0=page0,
            dynamic_vram=dynamic_vram,
            sheet_rules=sheet_rules,
            overrides=overrides,
            source=source,
            sea_zora_areas=sea_zora_areas if sea_zora_areas is not None else _load_sea_zora_cast_ow_areas(),
        )

    @classmethod
    def from_compat_module(cls, cssc: Any) -> SpriteSheetRequirements:
        page0 = dict(getattr(cssc, "PAGE0_INDEPENDENT_SPRITES", {}))
        dynamic_vram = {
            sid: str(rec.get("name", f"sprite ${sid:02X}")) if isinstance(rec, dict) else str(rec)
            for sid, rec in getattr(cssc, "DYNAMIC_VRAM_SPRITES", {}).items()
        }
        sheet_rules: dict[int, dict[str, Any]] = {}
        for sid, rec in getattr(cssc, "SPRITE_SHEET_RULES", {}).items():
            alt = rec.get("alt_slot")
            sheet_rules[sid] = {
                "name": str(rec["name"]),
                "slot": int(rec["slot"]),
                "sheets": frozenset(rec["sheets"]),
                "scope": str(rec.get("scope", "both")),
                "alt_slot": (int(alt[0]), frozenset(alt[1])) if alt is not None else None,
            }
        overrides: dict[int, list[dict[str, Any]]] = {}
        for sid, ovs in getattr(cssc, "SPRITE_OVERRIDES", {}).items():
            compiled_ovs: list[dict[str, Any]] = []
            for ov in ovs:
                has_exempt = bool(ov.get("exempt"))
                has_dyn = ov.get("dynamic_vram") is not None
                if has_exempt or has_dyn:
                    ov_rec: dict[str, Any] = {"when": dict(ov["when"]), "exempt": has_exempt}
                    if has_dyn:
                        ov_rec["dynamic_vram"] = True
                    compiled_ovs.append(ov_rec)
                else:
                    alt = ov.get("alt_slot")
                    compiled_ovs.append({
                        "when": dict(ov["when"]),
                        "exempt": False,
                        "name": str(ov["name"]),
                        "slot": int(ov["slot"]),
                        "sheets": frozenset(ov["sheets"]),
                        "alt_slot": (int(alt[0]), frozenset(alt[1])) if alt is not None else None,
                    })
            overrides[sid] = compiled_ovs
        return cls(
            page0=page0,
            dynamic_vram=dynamic_vram,
            sheet_rules=sheet_rules,
            overrides=overrides,
            source="check_sprite_sheet_compat.py",
            sea_zora_areas=_load_sea_zora_cast_ow_areas(),
        )

    def has_static_rule(self, sid: int) -> bool:
        return sid not in self.page0 and sid not in self.dynamic_vram and sid in self.sheet_rules

    def _match_when(
        self,
        when: dict[str, Any],
        *,
        scope: str,
        context_id: int,
        phase: int,
        spr_gfx: int,
        sheets: Sequence[int] | None,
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
            chk_slot, disallowed = when["loaded_slot_not_in"]
            if sheets is None or chk_slot >= len(sheets) or sheets[chk_slot] in disallowed:
                return False
        if "contract_area" in when:
            key = when["contract_area"]
            default_val = 0x5A if key == "girl_maku_area" else -1
            area_val = (contracts or {}).get(key, default_val)
            if context_id != area_val:
                return False
        if "contract_area_set" in when:
            key = when["contract_area_set"]
            if contracts is not None and key in contracts:
                area_set = contracts[key]
            elif key == "sea_zora_cast_ow_areas":
                area_set = self.sea_zora_areas
            else:
                area_set = ()
            if context_id not in area_set:
                return False
        return True

    def resolve(
        self,
        sid: int,
        scope: str,
        context_id: int = -1,
        *,
        phase: int = -1,
        spr_gfx: int = -1,
        sheets: Sequence[int] | None = None,
        contracts: dict[str, Any] | None = None,
    ) -> tuple[str, int, frozenset[int], tuple[int, frozenset[int]] | None] | None:
        """Return (label, slot, allowed_sheets, alt_slot) or None if Page-0/dynamic/exempt."""
        if sid in self.page0 or sid in self.dynamic_vram:
            return None
        rule = self.sheet_rules.get(sid)
        if rule is None:
            return ("UNMAPPED", -1, frozenset(), None)
        for ov in self.overrides.get(sid, ()):
            if self._match_when(
                ov["when"],
                scope=scope,
                context_id=context_id,
                phase=phase,
                spr_gfx=spr_gfx,
                sheets=sheets,
                contracts=contracts,
            ):
                if ov.get("exempt") or ov.get("dynamic_vram"):
                    return None
                return (ov["name"], ov["slot"], ov["sheets"], ov.get("alt_slot"))
        return (rule["name"], rule["slot"], rule["sheets"], rule.get("alt_slot"))


_SPRITE_REQS_CACHE: dict[Path, SpriteSheetRequirements] = {}
_SHEET_INDEX_CACHE: dict[bytes, Any] = {}


def load_sprite_sheet_requirements(path: Path | None = None) -> SpriteSheetRequirements:
    """Load sprite sheet requirements from Data/qa/sprite_requirements.json (or compat fallback)."""
    if path is not None:
        resolved = Path(path).resolve()
        cached = _SPRITE_REQS_CACHE.get(resolved)
        if cached is not None:
            return cached
        doc = json.loads(resolved.read_text(encoding="utf-8"))
        reqs = SpriteSheetRequirements.from_json_doc(doc, source=str(resolved))
        _SPRITE_REQS_CACHE[resolved] = reqs
        return reqs

    default_path = DEFAULT_SPRITE_REQUIREMENTS_PATH.resolve()
    cached = _SPRITE_REQS_CACHE.get(default_path)
    if cached is not None:
        return cached
    if default_path.is_file():
        doc = json.loads(default_path.read_text(encoding="utf-8"))
        reqs = SpriteSheetRequirements.from_json_doc(doc, source=str(default_path))
        _SPRITE_REQS_CACHE[default_path] = reqs
        return reqs

    build_dir = str(REPO_ROOT / "Scripts" / "Build")
    if build_dir not in sys.path:
        sys.path.insert(0, build_dir)
    import check_sprite_sheet_compat as cssc  # noqa: PLC0415

    reqs = SpriteSheetRequirements.from_compat_module(cssc)
    _SPRITE_REQS_CACHE[default_path] = reqs
    return reqs


def _decode_sprite_blockset_bytes(rom: bytes, spriteset: int) -> tuple[int, int, int, int] | None:
    if spriteset < 0:
        return None
    off = SPRITE_BLOCKSET_PC + spriteset * 4
    if off + 4 > len(rom):
        return None
    raw = rom[off : off + 4]
    vals = [(b + 0x73) if b != 0 else 0 for b in raw]
    return (vals[0], vals[1], vals[2], vals[3])


def _try_import_scene_check() -> Any | None:
    qa_dir = str(Path(__file__).resolve().parent)
    if qa_dir not in sys.path:
        sys.path.insert(0, qa_dir)
    try:
        import scene_check as sc  # noqa: PLC0415
        return sc
    except Exception:
        return None


def _get_sheet_index(sc: Any, rom_raw: bytes, *, rom_key: bytes | None = None) -> Any | None:
    key = rom_key if rom_key is not None else hashlib.sha256(rom_raw).digest()
    idx = _SHEET_INDEX_CACHE.get(key)
    if idx is not None:
        return idx
    try:
        idx = sc.SheetIndex(rom_raw)
    except Exception:
        return None
    if len(_SHEET_INDEX_CACHE) >= 2:
        _SHEET_INDEX_CACHE.clear()
    _SHEET_INDEX_CACHE[key] = idx
    return idx


def _read_page1_vram_bytes(rt: Any, page1: int) -> bytes | None:
    byte_addr = (page1 & 0x7FFF) * 2
    if hasattr(rt, "read_vram_bytes"):
        data = rt.read_vram_bytes(byte_addr, 0x2000)
        return bytes(data) if data is not None else None
    if hasattr(rt, "scene_dump"):
        dump = rt.scene_dump()
        vram = dump.get("vram") if isinstance(dump, dict) else None
        if isinstance(vram, (bytes, bytearray)) and len(vram) >= 0x2000:
            buf = bytes(vram)
            if byte_addr + 0x2000 <= len(buf):
                return buf[byte_addr : byte_addr + 0x2000]
            return (buf + buf)[byte_addr : byte_addr + 0x2000]
    return None


def _match_page1_slots_with_scene_check(
    sc: Any, index: Any, page1_bytes: bytes
) -> tuple[tuple[int | None, int | None, int | None, int | None], tuple[int, int, int, int]]:
    """Reuse Scripts/QA/scene_check.py Page-1 4-slot VRAM matching logic."""
    holds: list[int | None] = [None, None, None, None]
    nonblanks: list[int] = [0, 0, 0, 0]
    for s in range(4):
        chars = [
            sc.canon3(sc.decode_vram_tile(page1_bytes, (s * 64 + i) * 16))
            for i in range(64)
        ]
        best, score, nonblank = index.slot_holds(chars)
        holds[s] = best if score >= max(4, nonblank // 4) else None
        nonblanks[s] = nonblank
    return (
        (holds[0], holds[1], holds[2], holds[3]),
        (nonblanks[0], nonblanks[1], nonblanks[2], nonblanks[3]),
    )


@dataclass
class TripwireConfig:
    enable_module_zero: bool = True
    enable_pc_range: bool = True
    enable_spc_hang: bool = True
    spc_hang_frames: int = 60
    enable_aa1_change: bool = True
    allow_aa1_change_on_transition: bool = True
    enable_oam_overflow: bool = True
    # Sprite OAM allocator windows (gauntlet shim): two allocations in one
    # sprite frame overlapping (vanilla's full-region backup offsets), and,
    # a STA ($90/$92),Y past the bytes $0DBB0A handed out at that base.
    # Both are on by default; OOS_TRIPWIRE_OAM_OVERRUN=0 turns overrun off for
    # a diagnostic run. The soldier spawn-frame and Giant ChuChu overruns that
    # kept it opt-in are fixed (Core/oam_alloc_guard.asm rule 3,
    # Sprites/Enemies/helmet_chuchu.asm subtypes >= $04).
    enable_oam_alloc: bool = True
    enable_oam_alloc_overrun: bool = field(
        default_factory=lambda: os.environ.get("OOS_TRIPWIRE_OAM_OVERRUN") != "0")
    # The vanilla kill-frame write (the killing hit adds 4, or 2 for a burn, to
    # $0E40 after Sprite_TimersAndOAM sized the window; the sprite draws once
    # more and its shadow lands up to that many slots past its window) is
    # cosmetic, one frame long and done by vanilla Bari/Crab/Stalfos/Pokey too.
    # The shim reports it separately; it is counted in the run summary as
    # `oam_kill_frame_overrun` and does not fail the run. Every other overrun
    # stays a hard `oam_alloc_overrun`. OOS_TRIPWIRE_OAM_KILL_FRAME_STRICT=1
    # makes the kill-frame write a hard `oam_alloc_overrun` again.
    oam_kill_frame_strict: bool = field(
        default_factory=lambda: os.environ.get("OOS_TRIPWIRE_OAM_KILL_FRAME_STRICT") == "1")
    # The vanilla absorbable shadow write (F6c): while a fresh drop's $0E10 timer
    # runs, SpriteDraw_Absorbable re-allocates a fixed 12-byte (3-slot) region C
    # window, and SpriteDraw_Shadow stores at slot ($0E40 & $1F) = 3 for bomb and
    # arrow refills ($0E40 = $83), one slot past it, every frame for 48 frames.
    # Only that store, still inside region C, is counted as
    # `oam_absorb_shadow_overrun`; OOS_TRIPWIRE_OAM_ABSORB_SHADOW_STRICT=1 makes it
    # a hard `oam_alloc_overrun` again.
    oam_absorb_shadow_strict: bool = field(
        default_factory=lambda: os.environ.get("OOS_TRIPWIRE_OAM_ABSORB_SHADOW_STRICT") == "1")
    enable_ee_change: bool = True
    enable_hp_drop: bool = True
    max_hp_drop: int = 16  # 16 = 2 full hearts (8 = 1 heart)
    # Softlock: Link's position, module/sub, room and area are unchanged for
    # `stuck_frames` settled play frames (module $07/$09/$0B, sub 0, no text
    # box) while the controller held each of Up/Down/Left/Right for at least
    # `stuck_min_dir_frames` frames. Frames without a known input mask never
    # count, so runners that do not report input cannot trip it. 1200 frames
    # (20 s) is well beyond any scripted freeze seen in normal play.
    enable_stuck: bool = False
    stuck_frames: int = 1200
    stuck_min_dir_frames: int = 16
    # Black screen: forced blank or INIDISP brightness 0 for more than
    # `black_screen_frames` consecutive frames after leaving the title, outside
    # BLACK_SCREEN_EXEMPT_MODULES. Room/area loads blank for well under 120
    # frames; 900 frames (15 s) leaves a wide margin for long fades.
    # For diagnostic replays set OOS_TRIPWIRE_BLACK_SCREEN=1 with --tripwires.
    enable_black_screen: bool = field(
        default_factory=lambda: os.environ.get("OOS_TRIPWIRE_BLACK_SCREEN") == "1")
    black_screen_frames: int = 900
    # Lag streak (opt-in; off by default; OOS_TRIPWIRE_LAG_STREAK=1 enables).
    # Fires after `lag_streak_frames` consecutive game-loop lag frames inside
    # GAMEPLAY_FAMILY_MODULES after leaving title (same default 4 as L328).
    enable_lag_streak: bool = field(
        default_factory=lambda: os.environ.get("OOS_TRIPWIRE_LAG_STREAK") == "1")
    lag_streak_frames: int = 4
    lag_streak_exempt_transitions: bool = False
    # Off-screen OAM (opt-in; off by default; OOS_TRIPWIRE_OFFSCREEN_OAM=1 enables).
    # Same bounds as L328 / AGENTS.md rule 4 (0..255 x 24..216) on settled playable
    # frames (module $07/$09/$0B, sub 0), ignoring parked Y >= $E0 and left-edge
    # partial clip X9 496..511 (-16..-1).
    enable_offscreen_oam: bool = field(
        default_factory=lambda: os.environ.get("OOS_TRIPWIRE_OFFSCREEN_OAM") == "1")
    oam_x_min: int = OAM_DEFAULT_X_MIN
    oam_x_max: int = OAM_DEFAULT_X_MAX
    oam_y_min: int = OAM_DEFAULT_Y_MIN
    oam_y_max: int = OAM_DEFAULT_Y_MAX
    # Sprite-sheet mismatch at spawn (opt-in; off by default;
    # OOS_TRIPWIRE_SPRITE_SHEET=1 enables). Reuses Scripts/QA/scene_check.py
    # Page-1 slot matching and Data/qa/sprite_requirements.json.
    enable_sprite_sheet_mismatch: bool = field(
        default_factory=lambda: os.environ.get("OOS_TRIPWIRE_SPRITE_SHEET") == "1")
    sprite_requirements_path: Path | None = None
    sprite_sheet_resolver: Callable[
        [Any, int],
        tuple[Sequence[int | None], Sequence[int] | None, Sequence[int] | None] | None,
    ] | None = None
    rom_bank_count: int = 64
    extra_code_ranges: tuple[tuple[int, int], ...] = ()
    dump_dir: Path | None = None
    save_screenshot: bool = True
    raise_on_hit: bool = False


@dataclass
class FrameSnapshot:
    frame: int
    module: int
    sub: int = 0
    room: int = 0
    area: int = 0
    pc: int = 0x008034
    wild_pc: int = 0
    spc_wait_ops: int = 0
    active_ops: int = 0
    aa1: int = 0
    oam_overflow_pc: int = 0
    oam_overflow_addr: int = 0
    oam_index_written: int | None = None
    oam_alloc_overrun_pc: int = 0
    oam_alloc_overrun_addr: int = 0
    oam_alloc_overrun_base: int = 0
    oam_alloc_overrun_size: int = 0
    oam_alloc_overlap_base: int = 0
    oam_alloc_overlap_size: int = 0
    oam_alloc_overlap_with: int = 0
    oam_alloc_overlap_with_size: int = 0
    oam_alloc_overlap_sprite: int = 0
    oam_alloc_overrun_sprite: int = 0
    oam_alloc_overrun_e40: int = 0
    oam_alloc_overlap_caller: int = 0
    oam_alloc_overlap_with_caller: int = 0
    oam_alloc_overrun_caller: int = 0
    oam_alloc_overrun_state: int = 0
    oam_kill_frame_pc: int = 0
    oam_kill_frame_addr: int = 0
    oam_kill_frame_base: int = 0
    oam_kill_frame_size: int = 0
    oam_kill_frame_sprite: int = 0
    oam_kill_frame_e40: int = 0
    oam_kill_frame_state: int = 0
    oam_kill_frame_slots: int = 0
    oam_absorb_shadow_pc: int = 0
    oam_absorb_shadow_addr: int = 0
    oam_absorb_shadow_base: int = 0
    oam_absorb_shadow_size: int = 0
    oam_absorb_shadow_sprite: int = 0
    oam_absorb_shadow_e40: int = 0
    oam_absorb_shadow_state: int = 0
    oam_absorb_shadow_slots: int = 0
    ee: int = 0
    tact_stair: int = 0
    tact_auto_stair: int = 0
    stair_step: int = 0
    hdoor: int = 0
    hp: int = 0
    max_hp: int = 0
    # Optional inputs for the stuck / black-screen rules (None = unknown).
    link_x: int | None = None
    link_y: int | None = None
    msg_sub: int = 0
    input_mask: int | None = None
    forced_blank: bool | None = None
    brightness: int | None = None
    # Optional inputs for lag_streak / offscreen_oam / sprite_sheet_mismatch (None = unknown).
    frame_1a: int | None = None
    lag_frame: bool | None = None
    nmi_sampled: bool | None = None
    oam_entries: Sequence[Any] | None = None
    oam_bytes: bytes | None = None
    indoors: int | None = None
    spriteset: int | None = None
    ow_phase: int | None = None
    sprite_slots: Sequence[tuple[int, int, int]] | None = None
    loaded_sprite_sheets: Sequence[int | None] | None = None
    slot_nonblank_counts: Sequence[int] | None = None
    blockset_sprite_sheets: Sequence[int | None] | None = None
    fall_state: int = 0
    link_state: int = 0


@dataclass
class TripwireHit:
    name: str
    frame: int
    reason: str
    details: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "frame": self.frame,
            "reason": self.reason,
            "details": self.details,
            "artifacts": self.artifacts,
        }


class TripwireTriggered(RuntimeError):
    """Optional exception raised on first tripwire hit when raise_on_hit=True."""

    def __init__(self, hit: TripwireHit):
        super().__init__(f"[{hit.name}] frame {hit.frame}: {hit.reason}")
        self.hit = hit


class TripwireMonitor:
    """Stateful per-frame tripwire evaluator and first-hit artifact dumper."""

    def __init__(self, config: TripwireConfig | None = None):
        self.config = config or TripwireConfig()
        self.first_hit: TripwireHit | None = None
        self._prev: FrameSnapshot | None = None
        self._has_left_title: bool = False
        self._spc_hang_streak: int = 0
        self.frames_checked: int = 0
        # Vanilla kill-frame OAM writes (counted, not failed).
        self.oam_kill_frame_count: int = 0
        self.oam_kill_frame_frames: int = 0
        self.oam_kill_frame_first: dict[str, Any] | None = None
        self.oam_kill_frame_last: dict[str, Any] | None = None
        # Vanilla absorbable shadow OAM writes (counted, not failed).
        self.oam_absorb_shadow_count: int = 0
        self.oam_absorb_shadow_frames: int = 0
        self.oam_absorb_shadow_first: dict[str, Any] | None = None
        self.oam_absorb_shadow_last: dict[str, Any] | None = None
        # Vanilla Save & Quit returns to the title module (counted, not failed).
        self.save_and_quit_count: int = 0
        self.save_and_quit_first: dict[str, Any] | None = None
        self.save_and_quit_last: dict[str, Any] | None = None
        self._stuck_key: tuple[int, ...] | None = None
        self._stuck_streak: int = 0
        self._stuck_dir_frames: dict[str, int] = {}
        self._black_streak: int = 0
        self._lag_streak: int = 0
        self._sprite_context: tuple[int, int, int] | None = None
        self._prev_sprite_slots: dict[int, int] = {}
        self._pending_sprite_spawns: dict[int, tuple[int, int]] = {}
        self._sprite_requirements: SpriteSheetRequirements | None = None
        self._vram_slot_cache: dict[
            tuple[bytes, int, bytes],
            tuple[tuple[int | None, int | None, int | None, int | None], tuple[int, int, int, int]],
        ] = {}

    @property
    def tripped(self) -> bool:
        return self.first_hit is not None

    def reset(self) -> None:
        """Reset all tracking state including any latched hit."""
        self.first_hit = None
        self._prev = None
        self._has_left_title = False
        self._spc_hang_streak = 0
        self.frames_checked = 0
        self.oam_kill_frame_count = 0
        self.oam_kill_frame_frames = 0
        self.oam_kill_frame_first = None
        self.oam_kill_frame_last = None
        self.oam_absorb_shadow_count = 0
        self.oam_absorb_shadow_frames = 0
        self.oam_absorb_shadow_first = None
        self.oam_absorb_shadow_last = None
        self.save_and_quit_count = 0
        self.save_and_quit_first = None
        self.save_and_quit_last = None
        self._reset_stuck()
        self._black_streak = 0
        self._lag_streak = 0
        self._reset_sprite_spawn_state()

    def _reset_stuck(self) -> None:
        self._stuck_key = None
        self._stuck_streak = 0
        self._stuck_dir_frames = {name: 0 for name in DIRECTION_BITS}

    def _reset_sprite_spawn_state(self) -> None:
        self._sprite_context = None
        self._prev_sprite_slots.clear()
        self._pending_sprite_spawns.clear()

    def notify_discontinuity(self) -> None:
        """Clear previous-frame baselines after a state load or manual warp."""
        self._prev = None
        self._spc_hang_streak = 0
        self._reset_stuck()
        self._black_streak = 0
        self._lag_streak = 0
        self._reset_sprite_spawn_state()

    def _stuck_eligible(self, cur: FrameSnapshot) -> bool:
        return (
            cur.module in PLAYABLE_MODULES
            and cur.sub == 0
            and cur.msg_sub == 0
            and cur.link_x is not None
            and cur.link_y is not None
            and cur.input_mask is not None
        )

    def _update_stuck(self, cur: FrameSnapshot) -> TripwireHit | None:
        cfg = self.config
        if not self._stuck_eligible(cur):
            self._reset_stuck()
            return None
        key = (cur.module, cur.sub, cur.room, cur.area, cur.link_x, cur.link_y)
        if key != self._stuck_key:
            self._reset_stuck()
            self._stuck_key = key
        self._stuck_streak += 1
        for name, bit in DIRECTION_BITS.items():
            if cur.input_mask & bit:
                self._stuck_dir_frames[name] += 1
        if self._stuck_streak < cfg.stuck_frames:
            return None
        if min(self._stuck_dir_frames.values()) < cfg.stuck_min_dir_frames:
            return None
        return TripwireHit(
            name=TRIPWIRE_STUCK,
            frame=cur.frame,
            reason=(
                f"Link frozen at ({cur.link_x},{cur.link_y}) in module ${cur.module:02X} "
                f"for {self._stuck_streak} frames while every direction was held"
            ),
            details={
                "streak_frames": self._stuck_streak,
                "limit_frames": cfg.stuck_frames,
                "direction_frames": dict(self._stuck_dir_frames),
                "link_x": cur.link_x,
                "link_y": cur.link_y,
                "module": cur.module,
                "sub": cur.sub,
                "room": cur.room,
                "area": cur.area,
                "pc": f"${cur.pc:06X}",
            },
        )

    def _update_black_screen(self, cur: FrameSnapshot) -> TripwireHit | None:
        cfg = self.config
        if cur.forced_blank is None and cur.brightness is None:
            self._black_streak = 0
            return None
        dark = bool(cur.forced_blank) or cur.brightness == 0
        if not dark or not self._has_left_title or cur.module in BLACK_SCREEN_EXEMPT_MODULES:
            self._black_streak = 0
            return None
        self._black_streak += 1
        if self._black_streak <= cfg.black_screen_frames:
            return None
        return TripwireHit(
            name=TRIPWIRE_BLACK_SCREEN,
            frame=cur.frame,
            reason=(
                f"Screen black (forced_blank={bool(cur.forced_blank)}, brightness={cur.brightness}) "
                f"for {self._black_streak} frames (limit {cfg.black_screen_frames})"
            ),
            details={
                "streak_frames": self._black_streak,
                "limit_frames": cfg.black_screen_frames,
                "module": cur.module,
                "sub": cur.sub,
                "room": cur.room,
                "area": cur.area,
                "pc": f"${cur.pc:06X}",
            },
        )

    def _is_lag_frame(self, prev: FrameSnapshot | None, cur: FrameSnapshot) -> bool:
        if cur.nmi_sampled is False:
            return False
        if cur.lag_frame is not None:
            return bool(cur.lag_frame)
        if prev is not None and prev.frame_1a is not None and cur.frame_1a is not None:
            return cur.frame_1a == prev.frame_1a
        return False

    def _update_lag_streak(self, prev: FrameSnapshot | None, cur: FrameSnapshot) -> TripwireHit | None:
        cfg = self.config
        in_transition = cur.sub != 0
        if (
            not self._has_left_title
            or cur.module not in GAMEPLAY_FAMILY_MODULES
            or (cfg.lag_streak_exempt_transitions and in_transition)
        ):
            self._lag_streak = 0
            return None
        if not self._is_lag_frame(prev, cur):
            self._lag_streak = 0
            return None
        self._lag_streak += 1
        limit = max(1, int(cfg.lag_streak_frames))
        if self._lag_streak < limit:
            return None
        frame_1a_text = f" ($7E001A=0x{cur.frame_1a:02X})" if cur.frame_1a is not None else ""
        return TripwireHit(
            name=TRIPWIRE_LAG_STREAK,
            frame=cur.frame,
            reason=f"Lag streak {self._lag_streak} frames (limit {limit}){frame_1a_text}",
            details={
                "streak_frames": self._lag_streak,
                "limit_frames": limit,
                "frame_1a": cur.frame_1a,
                "in_transition": in_transition,
                "module": cur.module,
                "sub": cur.sub,
                "room": cur.room,
                "area": cur.area,
                "pc": f"${cur.pc:06X}",
            },
        )

    def _check_offscreen_oam(self, cur: FrameSnapshot) -> TripwireHit | None:
        cfg = self.config
        if cur.module not in PLAYABLE_MODULES or cur.sub != 0:
            return None
        raw_entries: Sequence[Any] | None = cur.oam_entries
        if raw_entries is None and cur.oam_bytes is not None:
            raw_entries = decode_oam_buffer(cur.oam_bytes)
        if raw_entries is None:
            return None

        active_oam = 0
        violations: list[dict[str, Any]] = []
        for idx, raw in enumerate(raw_entries):
            entry = _normalize_oam_entry(raw, idx)
            y = entry["y"]
            if y >= OAM_PARKED_Y_MIN:
                continue
            active_oam += 1
            x = entry["x"]
            y_out = y < cfg.oam_y_min or y > cfg.oam_y_max
            left_clip = cfg.oam_x_min <= 0 and OAM_LEFT_WRAP_X_MIN <= x < 0
            x_out = (not left_clip) and (x < cfg.oam_x_min or x > cfg.oam_x_max)
            if y_out or x_out:
                violations.append(entry)

        if not violations:
            return None
        sample = violations[0]
        return TripwireHit(
            name=TRIPWIRE_OFFSCREEN_OAM,
            frame=cur.frame,
            reason=(
                f"OAM slot {sample['slot']} at ({sample['x']}, {sample['y']}) "
                f"outside {cfg.oam_x_min}..{cfg.oam_x_max} x {cfg.oam_y_min}..{cfg.oam_y_max} "
                f"({len(violations)} violation(s))"
            ),
            details={
                "violation_count": len(violations),
                "active_oam": active_oam,
                "sample": sample,
                "violations": violations[:8],
                "bounds": {
                    "x_min": cfg.oam_x_min,
                    "x_max": cfg.oam_x_max,
                    "y_min": cfg.oam_y_min,
                    "y_max": cfg.oam_y_max,
                },
                "module": cur.module,
                "sub": cur.sub,
                "room": cur.room,
                "area": cur.area,
                "pc": f"${cur.pc:06X}",
            },
        )

    def _get_sprite_requirements(self) -> SpriteSheetRequirements:
        if self._sprite_requirements is None:
            self._sprite_requirements = load_sprite_sheet_requirements(self.config.sprite_requirements_path)
        return self._sprite_requirements

    def _resolve_runtime_sprite_sheets(
        self, rt: Any, spriteset: int
    ) -> tuple[Sequence[int | None], Sequence[int] | None, Sequence[int] | None] | None:
        cfg = self.config
        if cfg.sprite_sheet_resolver is not None:
            return cfg.sprite_sheet_resolver(rt, spriteset)

        rom_bytes = getattr(rt, "rom_bytes", None)
        if not isinstance(rom_bytes, (bytes, bytearray)):
            return None
        rom_raw = bytes(rom_bytes)
        expected = _decode_sprite_blockset_bytes(rom_raw, spriteset)

        sc = _try_import_scene_check()
        if sc is not None:
            page1 = int(getattr(sc, "DEFAULT_OBSEL_PAGE1", 0x5000))
            if hasattr(rt, "ppu_snapshot"):
                try:
                    ppu = rt.ppu_snapshot()
                    if isinstance(ppu, dict) and "obj_tile_adr2" in ppu:
                        page1 = int(ppu["obj_tile_adr2"])
                except Exception:
                    pass
            page1_bytes = _read_page1_vram_bytes(rt, page1)
            if page1_bytes is not None and len(page1_bytes) >= 0x2000:
                rom_key = hashlib.sha256(rom_raw).digest()
                index = _get_sheet_index(sc, rom_raw, rom_key=rom_key)
                if index is not None:
                    cache_key = (rom_key, page1 & 0x7FFF, page1_bytes)
                    cached = self._vram_slot_cache.get(cache_key)
                    if cached is None:
                        holds, nonblanks = _match_page1_slots_with_scene_check(sc, index, page1_bytes)
                        if len(self._vram_slot_cache) >= 32:
                            self._vram_slot_cache.clear()
                        self._vram_slot_cache[cache_key] = (holds, nonblanks)
                    else:
                        holds, nonblanks = cached
                    if (
                        hasattr(index, "blockset")
                        and spriteset >= 0
                        and (SPRITE_BLOCKSET_PC + spriteset * 4 + 4) <= len(rom_raw)
                    ):
                        expected = tuple(index.blockset(spriteset))
                    return (holds, nonblanks, expected)

        if expected is not None:
            holds_fb = tuple(s if s != 0 else None for s in expected)
            return (holds_fb, None, expected)
        return None

    def _update_sprite_sheet_mismatch(
        self,
        cur: FrameSnapshot,
        *,
        sheet_loader: Callable[
            [],
            tuple[Sequence[int | None], Sequence[int] | None, Sequence[int] | None] | None,
        ] | None = None,
    ) -> TripwireHit | None:
        if cur.module in SPRITE_LOAD_MODULES:
            self._reset_sprite_spawn_state()
            return None
        if cur.module not in PLAYABLE_MODULES:
            return None
        if cur.sprite_slots is None:
            return None

        is_indoors = bool(cur.indoors) if cur.indoors is not None else (cur.module == 0x07)
        ctx_key = (1 if is_indoors else 0, cur.room if is_indoors else 0, 0 if is_indoors else cur.area)
        if self._sprite_context is not None and ctx_key != self._sprite_context:
            self._prev_sprite_slots.clear()
            self._pending_sprite_spawns.clear()
        self._sprite_context = ctx_key

        cur_live: dict[int, tuple[int, int]] = {}
        for slot_idx, state, sid in cur.sprite_slots:
            if state >= SPRITE_STATE_INIT:
                cur_live[int(slot_idx)] = (int(state), int(sid) & 0xFF)

        # Drop pending spawns that despawned or were replaced before settled evaluation.
        for slot_idx in list(self._pending_sprite_spawns):
            pending_sid, _defer = self._pending_sprite_spawns[slot_idx]
            live_entry = cur_live.get(slot_idx)
            if live_entry is None or live_entry[1] != pending_sid:
                del self._pending_sprite_spawns[slot_idx]

        # Record newly spawned live sprites (0/dead -> active, or sprite ID change).
        for slot_idx, (_state, sid) in cur_live.items():
            if self._prev_sprite_slots.get(slot_idx) != sid:
                self._pending_sprite_spawns[slot_idx] = (sid, 0)

        self._prev_sprite_slots = {slot_idx: sid for slot_idx, (_state, sid) in cur_live.items()}

        # Wait until settled playable frame with display unblanked so room/NMI DMAs finish.
        if cur.sub != 0 or cur.forced_blank is True or not self._pending_sprite_spawns:
            return None

        ready_spawns: list[tuple[int, int, int]] = []
        for slot_idx in sorted(self._pending_sprite_spawns):
            sid, defer_count = self._pending_sprite_spawns[slot_idx]
            state = cur_live[slot_idx][0]
            # State $08 (SpritePrep/init) can queue a 1-frame NMI DMA upload; wait 1 settled frame.
            if state == SPRITE_STATE_INIT and defer_count < 1:
                self._pending_sprite_spawns[slot_idx] = (sid, defer_count + 1)
                continue
            del self._pending_sprite_spawns[slot_idx]
            ready_spawns.append((slot_idx, state, sid))

        if not ready_spawns:
            return None

        reqs = self._get_sprite_requirements()
        candidates = [item for item in ready_spawns if reqs.has_static_rule(item[2])]
        if not candidates:
            return None

        holds = cur.loaded_sprite_sheets
        nonblanks = cur.slot_nonblank_counts
        blockset_sheets = cur.blockset_sprite_sheets
        if holds is None and sheet_loader is not None:
            resolved_slots = sheet_loader()
            if resolved_slots is not None:
                holds, nonblanks, blockset_sheets = resolved_slots
        if holds is None or len(holds) < 4:
            return None

        override_sheets = [
            int(s) if s is not None else 0
            for s in (blockset_sheets if blockset_sheets is not None and len(blockset_sheets) >= 4 else holds)[:4]
        ]
        scope = "dungeon" if is_indoors else "ow"
        context_id = cur.room if is_indoors else cur.area
        phase = cur.ow_phase if cur.ow_phase is not None else -1
        spr_gfx = cur.spriteset if cur.spriteset is not None else -1

        for slot_idx, state, sid in candidates:
            req = reqs.resolve(
                sid,
                scope,
                context_id,
                phase=phase,
                spr_gfx=spr_gfx,
                sheets=override_sheets,
            )
            if req is None:
                continue
            label, req_slot, allowed, alt = req
            if req_slot < 0 or req_slot >= 4:
                continue
            loaded = holds[req_slot]
            primary_ok = (loaded in allowed) or (loaded is None and 0 in allowed)
            alt_ok = alt is not None and 0 <= alt[0] < 4 and (
                (holds[alt[0]] in alt[1]) or (holds[alt[0]] is None and 0 in alt[1])
            )
            if primary_ok or alt_ok:
                continue
            # Match scene_check.py custom_slot guard: VRAM holds streamed art matching no ROM 3bpp sheet.
            if (
                loaded is None
                and nonblanks is not None
                and req_slot < len(nonblanks)
                and nonblanks[req_slot] >= SPRITE_CUSTOM_SLOT_MIN_NONBLANK
            ):
                continue

            expected_fmt = [f"${s:02X}" for s in sorted(allowed)]
            loaded_fmt = f"${loaded:02X}" if loaded is not None else "blank"
            all_loaded_fmt = [f"${s:02X}" if s is not None else "blank" for s in holds[:4]]
            return TripwireHit(
                name=TRIPWIRE_SPRITE_SHEET_MISMATCH,
                frame=cur.frame,
                reason=(
                    f"{label} (${sid:02X}, slot {slot_idx}) spawned needing Page-1 slot {req_slot} "
                    f"{'/'.join(expected_fmt)}, loaded {loaded_fmt}"
                ),
                details={
                    "sprite_slot": slot_idx,
                    "sprite_id": f"${sid:02X}",
                    "sprite_id_int": sid,
                    "sprite_state": state,
                    "sprite_name": label,
                    "required_slot": req_slot,
                    "allowed_sheets": expected_fmt,
                    "loaded_sheet": loaded_fmt,
                    "all_loaded_sheets": all_loaded_fmt,
                    "alt_slot": (
                        {"slot": alt[0], "allowed_sheets": [f"${s:02X}" for s in sorted(alt[1])]}
                        if alt is not None
                        else None
                    ),
                    "scope": scope,
                    "context_id": context_id,
                    "spriteset": cur.spriteset,
                    "requirements_source": reqs.source,
                    "module": cur.module,
                    "sub": cur.sub,
                    "room": cur.room,
                    "area": cur.area,
                    "pc": f"${cur.pc:06X}",
                },
            )
        return None

    def _is_settled_same_context(self, prev: FrameSnapshot, cur: FrameSnapshot) -> bool:
        return (
            cur.module in PLAYABLE_MODULES
            and prev.module == cur.module
            and cur.sub == 0
            and prev.sub == 0
            and cur.room == prev.room
            and cur.area == prev.area
        )

    def _has_stair_or_door_event(self, prev: FrameSnapshot, cur: FrameSnapshot) -> bool:
        if not self._is_settled_same_context(prev, cur):
            return True
        return any(
            v != 0
            for v in (
                cur.tact_stair,
                prev.tact_stair,
                cur.tact_auto_stair,
                prev.tact_auto_stair,
                cur.stair_step,
                prev.stair_step,
                cur.hdoor,
                prev.hdoor,
            )
        )

    def _has_pit_or_ledge_event(self, prev: FrameSnapshot, cur: FrameSnapshot) -> bool:
        return (
            # SLIP=1 means near a pit. Only 2 and 3 independently establish a fall.
            cur.fall_state in (2, 3)
            or prev.fall_state in (2, 3)
            or cur.link_state in PIT_OR_LEDGE_LINK_STATES
            or prev.link_state in PIT_OR_LEDGE_LINK_STATES
        )

    def _has_layer_change_event(self, prev: FrameSnapshot, cur: FrameSnapshot) -> bool:
        return self._has_stair_or_door_event(prev, cur) or self._has_pit_or_ledge_event(prev, cur)

    @staticmethod
    def _is_save_and_quit_return(prev: FrameSnapshot | None, cur: FrameSnapshot) -> bool:
        """Module $00 entered through vanilla GameOver_SaveAndQuit on this frame.

        Only the frame that enters $00 qualifies: the predecessor must be the pause
        Save & Quit module $17, or the Game Over choice (module $12 sub $09), and
        InitializeTriforceIntro must have set the title submodule $0A. A drop to $00
        from gameplay ($07/$09/...), from another module, with no predecessor (after
        a discontinuity) or with any other submodule stays a `module_zero` hit.
        """
        if prev is None or cur.module != 0x00 or cur.sub != SAVE_AND_QUIT_TITLE_SUB:
            return False
        if prev.module == SAVE_AND_QUIT_MODULE:
            return True
        return prev.module == GAME_OVER_MODULE and prev.sub == GAME_OVER_CHOICE_SUB

    def _in_spc_handshake(self, cur: FrameSnapshot) -> bool:
        if is_spc_handshake_pc(cur.pc):
            return True
        if cur.active_ops > 0 and cur.spc_wait_ops > 0:
            return cur.spc_wait_ops * 2 >= cur.active_ops
        return False

    def check_frame(
        self,
        cur: FrameSnapshot,
        *,
        sheet_loader: Callable[
            [],
            tuple[Sequence[int | None], Sequence[int] | None, Sequence[int] | None] | None,
        ] | None = None,
    ) -> TripwireHit | None:
        """Evaluate all enabled tripwire rules on a single FrameSnapshot."""
        if self.first_hit is not None:
            return None

        cfg = self.config
        prev = self._prev
        self.frames_checked += 1

        if cur.module != 0x00:
            self._has_left_title = True

        hit: TripwireHit | None = None

        # 1. Module ($10) -> $00 outside title
        if self._has_left_title and self._is_save_and_quit_return(prev, cur):
            # Vanilla Save & Quit: the game is back on the title, as at cold boot,
            # so title-gated rules rearm when it leaves $00 again (file select).
            self._has_left_title = False
            sq = {
                "frame": cur.frame,
                "prev_module": f"${prev.module:02X}" if prev else None,
                "prev_sub": f"${prev.sub:02X}" if prev else None,
                "room": cur.room,
                "area": cur.area,
            }
            self.save_and_quit_count += 1
            if self.save_and_quit_first is None:
                self.save_and_quit_first = sq
            self.save_and_quit_last = sq
        if hit is None and cfg.enable_module_zero:
            if self._has_left_title and cur.module == 0x00:
                hit = TripwireHit(
                    name=TRIPWIRE_MODULE_ZERO,
                    frame=cur.frame,
                    reason=(
                        f"Module ($10) dropped to $00 outside title "
                        f"(prev_module=${prev.module:02X})" if prev else
                        "Module ($10) dropped to $00 outside title"
                    ),
                    details={
                        "module": cur.module,
                        "prev_module": prev.module if prev else None,
                        "room": cur.room,
                        "area": cur.area,
                        "pc": f"${cur.pc:06X}",
                    },
                )

        # 2a. PC outside known code ranges
        if hit is None and cfg.enable_pc_range:
            bad_pc: int | None = None
            if cur.wild_pc != 0 and not is_known_code_pc(
                cur.wild_pc,
                rom_bank_count=cfg.rom_bank_count,
                extra_ranges=cfg.extra_code_ranges,
            ):
                bad_pc = cur.wild_pc
            elif not is_known_code_pc(
                cur.pc,
                rom_bank_count=cfg.rom_bank_count,
                extra_ranges=cfg.extra_code_ranges,
            ):
                bad_pc = cur.pc
            if bad_pc is not None:
                hit = TripwireHit(
                    name=TRIPWIRE_PC_OUT_OF_RANGE,
                    frame=cur.frame,
                    reason=f"PC ${bad_pc:06X} outside known LoROM code ranges",
                    details={
                        "bad_pc": f"${bad_pc:06X}",
                        "end_pc": f"${cur.pc:06X}",
                        "rom_bank_count": cfg.rom_bank_count,
                        "module": cur.module,
                        "room": cur.room,
                    },
                )

        # 2b. Stuck in SPC handshake $00:8891-8894 for > spc_hang_frames
        if hit is None and cfg.enable_spc_hang:
            if self._in_spc_handshake(cur):
                self._spc_hang_streak += 1
                if self._spc_hang_streak > cfg.spc_hang_frames:
                    hit = TripwireHit(
                        name=TRIPWIRE_SPC_HANDSHAKE_HANG,
                        frame=cur.frame,
                        reason=(
                            f"Stuck in SPC handshake $00:8891-8894 for "
                            f"{self._spc_hang_streak} frames (limit {cfg.spc_hang_frames})"
                        ),
                        details={
                            "streak_frames": self._spc_hang_streak,
                            "limit_frames": cfg.spc_hang_frames,
                            "pc": f"${cur.pc:06X}",
                            "spc_wait_ops": cur.spc_wait_ops,
                            "active_ops": cur.active_ops,
                            "module": cur.module,
                            "room": cur.room,
                        },
                    )
            else:
                self._spc_hang_streak = 0

        # 3. $0AA1 (BGSET1) change
        if hit is None and cfg.enable_aa1_change and prev is not None:
            if cur.aa1 != prev.aa1:
                allowed = cfg.allow_aa1_change_on_transition and not self._is_settled_same_context(prev, cur)
                if not allowed:
                    hit = TripwireHit(
                        name=TRIPWIRE_AA1_CHANGED,
                        frame=cur.frame,
                        reason=f"BGSET1 ($0AA1) changed ${prev.aa1:02X} -> ${cur.aa1:02X}",
                        details={
                            "prev_aa1": prev.aa1,
                            "aa1": cur.aa1,
                            "module": cur.module,
                            "sub": cur.sub,
                            "room": cur.room,
                            "area": cur.area,
                        },
                    )

        # 4. OAM index write past slot 127
        if hit is None and cfg.enable_oam_overflow:
            cold_boot_clear = (
                not self._has_left_title
                and cur.module == 0x00
                and cur.oam_overflow_pc != 0
                and is_cold_boot_wram_clear_pc(cur.oam_overflow_pc)
            )
            if cur.oam_overflow_pc != 0 and not cold_boot_clear:
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_OVERFLOW,
                    frame=cur.frame,
                    reason=(
                        f"OAM write past slot 127 at PC ${cur.oam_overflow_pc:06X} "
                        f"-> WRAM ${cur.oam_overflow_addr:04X}"
                    ),
                    details={
                        "oam_overflow_pc": f"${cur.oam_overflow_pc:06X}",
                        "oam_overflow_addr": f"${cur.oam_overflow_addr:04X}",
                        "module": cur.module,
                        "room": cur.room,
                    },
                )
            elif cur.oam_index_written is not None and cur.oam_index_written > 127:
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_OVERFLOW,
                    frame=cur.frame,
                    reason=f"OAM index write past slot 127 (slot {cur.oam_index_written})",
                    details={
                        "oam_index_written": cur.oam_index_written,
                        "module": cur.module,
                        "room": cur.room,
                    },
                )

        # 4b. Sprite OAM allocation windows (shim-only; zero when not reported)
        if cfg.enable_oam_alloc and self._has_left_title and cur.oam_kill_frame_slots:
            kill = self._kill_frame_details(cur)
            if (hit is None and cfg.oam_kill_frame_strict and cfg.enable_oam_alloc_overrun
                    and cur.oam_alloc_overrun_pc == 0):
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_ALLOC_OVERRUN,
                    frame=cur.frame,
                    reason=(
                        f"OAM write past its allocation at PC ${cur.oam_kill_frame_pc:06X} -> "
                        f"${cur.oam_kill_frame_addr:04X} (vanilla kill-frame write, strict mode; window "
                        f"${cur.oam_kill_frame_base:04X}+{cur.oam_kill_frame_size} B; sprite "
                        f"${cur.oam_kill_frame_sprite >> 8:02X} slot {cur.oam_kill_frame_sprite & 0xFF}, "
                        f"state ${cur.oam_kill_frame_state:02X}, $0E40=${cur.oam_kill_frame_e40:02X})"
                    ),
                    details={**kill, "kill_frame": True},
                )
            else:
                self.oam_kill_frame_count += kill["sprites"]
                self.oam_kill_frame_frames += 1
                if self.oam_kill_frame_first is None:
                    self.oam_kill_frame_first = kill
                self.oam_kill_frame_last = kill
        if cfg.enable_oam_alloc and self._has_left_title and cur.oam_absorb_shadow_slots:
            shadow = self._absorb_shadow_details(cur)
            if (hit is None and cfg.oam_absorb_shadow_strict and cfg.enable_oam_alloc_overrun
                    and cur.oam_alloc_overrun_pc == 0):
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_ALLOC_OVERRUN,
                    frame=cur.frame,
                    reason=(
                        f"OAM write past its allocation at PC ${cur.oam_absorb_shadow_pc:06X} -> "
                        f"${cur.oam_absorb_shadow_addr:04X} (vanilla absorbable shadow write, strict mode; "
                        f"window ${cur.oam_absorb_shadow_base:04X}+{cur.oam_absorb_shadow_size} B from "
                        f"$06D251; sprite ${cur.oam_absorb_shadow_sprite >> 8:02X} slot "
                        f"{cur.oam_absorb_shadow_sprite & 0xFF}, $0E40=${cur.oam_absorb_shadow_e40:02X})"
                    ),
                    details={**shadow, "absorb_shadow": True},
                )
            else:
                self.oam_absorb_shadow_count += shadow["sprites"]
                self.oam_absorb_shadow_frames += 1
                if self.oam_absorb_shadow_first is None:
                    self.oam_absorb_shadow_first = shadow
                self.oam_absorb_shadow_last = shadow
        if hit is None and cfg.enable_oam_alloc and self._has_left_title:
            if cur.oam_alloc_overrun_pc != 0 and cfg.enable_oam_alloc_overrun:
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_ALLOC_OVERRUN,
                    frame=cur.frame,
                    reason=(
                        f"OAM write past its allocation at PC ${cur.oam_alloc_overrun_pc:06X} -> "
                        f"${cur.oam_alloc_overrun_addr:04X} (window ${cur.oam_alloc_overrun_base:04X}"
                        f"+{cur.oam_alloc_overrun_size} B; sprite ${cur.oam_alloc_overrun_sprite >> 8:02X}"
                        f" slot {cur.oam_alloc_overrun_sprite & 0xFF}, $0E40=${cur.oam_alloc_overrun_e40:02X},"
                        f" window from ${cur.oam_alloc_overrun_caller:06X})"
                    ),
                    details={
                        "pc": f"${cur.oam_alloc_overrun_pc:06X}",
                        "addr": f"${cur.oam_alloc_overrun_addr:04X}",
                        "base": f"${cur.oam_alloc_overrun_base:04X}",
                        "size": cur.oam_alloc_overrun_size,
                        "sprite_type": cur.oam_alloc_overrun_sprite >> 8,
                        "sprite_slot": cur.oam_alloc_overrun_sprite & 0xFF,
                        "e40": cur.oam_alloc_overrun_e40,
                        "state": cur.oam_alloc_overrun_state,
                        "window_caller": f"${cur.oam_alloc_overrun_caller:06X}",
                        "module": cur.module,
                        "room": cur.room,
                        "area": cur.area,
                    },
                )
            elif cur.oam_alloc_overlap_size != 0:
                spr = cur.oam_alloc_overlap_sprite
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_ALLOC_OVERLAP,
                    frame=cur.frame,
                    reason=(
                        f"OAM allocation ${cur.oam_alloc_overlap_base:03X}+{cur.oam_alloc_overlap_size} "
                        f"overlaps ${cur.oam_alloc_overlap_with:03X}+{cur.oam_alloc_overlap_with_size} "
                        f"(sprite ${spr >> 8:02X} slot {spr & 0xFF}; callers ${cur.oam_alloc_overlap_caller:06X}"
                        f" vs ${cur.oam_alloc_overlap_with_caller:06X})"
                    ),
                    details={
                        "base": cur.oam_alloc_overlap_base,
                        "size": cur.oam_alloc_overlap_size,
                        "with": cur.oam_alloc_overlap_with,
                        "with_size": cur.oam_alloc_overlap_with_size,
                        "sprite_type": spr >> 8,
                        "sprite_slot": spr & 0xFF,
                        "caller": f"${cur.oam_alloc_overlap_caller:06X}",
                        "with_caller": f"${cur.oam_alloc_overlap_with_caller:06X}",
                        "module": cur.module,
                        "room": cur.room,
                        "area": cur.area,
                    },
                )

        # 5. $EE change without a stair/door/pit/ledge event
        if hit is None and cfg.enable_ee_change and prev is not None:
            if cur.ee != prev.ee and not self._has_layer_change_event(prev, cur):
                hit = TripwireHit(
                    name=TRIPWIRE_EE_UNEXPECTED_CHANGE,
                    frame=cur.frame,
                    reason=f"Layer ($EE) changed {prev.ee} -> {cur.ee} without stair/door/pit event",
                    details={
                        "prev_ee": prev.ee,
                        "ee": cur.ee,
                        "module": cur.module,
                        "sub": cur.sub,
                        "room": cur.room,
                        "area": cur.area,
                        "link_state": cur.link_state,
                        "prev_link_state": prev.link_state,
                        "fall_state": cur.fall_state,
                        "prev_fall_state": prev.fall_state,
                    },
                )

        # 6. HP drop > configurable threshold
        if hit is None and cfg.enable_hp_drop and prev is not None:
            if (
                cur.module in PLAYABLE_MODULES
                and prev.module in PLAYABLE_MODULES
                and prev.hp > 0
                and cur.hp < prev.hp
                and (prev.max_hp == cur.max_hp or prev.max_hp == 0)
            ):
                drop = prev.hp - cur.hp
                if drop > cfg.max_hp_drop:
                    hit = TripwireHit(
                        name=TRIPWIRE_HP_DROP,
                        frame=cur.frame,
                        reason=f"HP dropped by {drop} ({prev.hp} -> {cur.hp}, threshold {cfg.max_hp_drop})",
                        details={
                            "prev_hp": prev.hp,
                            "hp": cur.hp,
                            "drop": drop,
                            "threshold": cfg.max_hp_drop,
                            "max_hp": cur.max_hp,
                            "module": cur.module,
                            "room": cur.room,
                        },
                    )

        # 7. Softlock: Link frozen while the pad pushes every direction (opt-in)
        if cfg.enable_stuck:
            stuck_hit = self._update_stuck(cur)
            if hit is None:
                hit = stuck_hit

        # 8. Black screen held too long (opt-in)
        if cfg.enable_black_screen:
            black_hit = self._update_black_screen(cur)
            if hit is None:
                hit = black_hit

        # 9. Consecutive game-loop lag frames (opt-in)
        if hit is None and cfg.enable_lag_streak:
            hit = self._update_lag_streak(prev, cur)

        # 10. Off-screen OAM outside 0..255 x 24..216 on settled playable frames (opt-in)
        if hit is None and cfg.enable_offscreen_oam:
            hit = self._check_offscreen_oam(cur)

        # 11. Sprite-sheet mismatch at spawn (opt-in)
        if hit is None and cfg.enable_sprite_sheet_mismatch:
            hit = self._update_sprite_sheet_mismatch(cur, sheet_loader=sheet_loader)

        self._prev = cur
        if hit is not None:
            self.first_hit = hit
        return hit

    def dump_hit_artifacts(
        self,
        rt: Any,
        hit: TripwireHit,
        out_dir: Path,
    ) -> dict[str, str]:
        """Save state, PC trail, WRAM snapshot, and JSON report for a tripwire hit."""
        out_dir.mkdir(parents=True, exist_ok=True)
        artifacts: dict[str, str] = {}

        # 1. Save emulator state
        state_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}.lssf"
        state_path.write_bytes(rt.save_state())
        artifacts["state"] = str(state_path)

        # 2. Dump full 128 KiB WRAM snapshot ($7E0000-$7FFFFF)
        wram_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}_wram.bin"
        wram_path.write_bytes(rt.read_wram_block(0x7E0000, 0x20000))
        artifacts["wram"] = str(wram_path)

        # 3. Dump PC trail (oldest -> newest) with resolved symbols
        pc_trail_raw: list[int] = rt.pc_trail() if hasattr(rt, "pc_trail") else []
        sym_index = getattr(rt, "sym_index", None)
        pc_trail_entries = [
            {
                "pc": f"${pc:06X}",
                "symbol": sym_index.resolve(pc) if sym_index is not None else f"${pc:06X}",
            }
            for pc in pc_trail_raw
        ]
        trail_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}_pc_trail.json"
        trail_path.write_text(
            json.dumps(
                {
                    "tripwire": hit.name,
                    "frame": hit.frame,
                    "count": len(pc_trail_entries),
                    "trail": pc_trail_entries,
                },
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        artifacts["pc_trail"] = str(trail_path)

        # 4. Optional PNG screenshot
        if self.config.save_screenshot and hasattr(rt, "save_screenshot"):
            shot_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}.png"
            rt.save_screenshot(shot_path)
            artifacts["screenshot"] = str(shot_path)

        # 5. Summary JSON report
        cpu = rt.cpu_state() if hasattr(rt, "cpu_state") else {}
        report_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}_report.json"
        hit.artifacts = artifacts
        report_payload = {
            "hit": hit.to_dict(),
            "cpu": cpu,
            "wram_summary": {
                "module": rt.u8(WRAM_MODULE),
                "sub": rt.u8(WRAM_SUB),
                "room": rt.u16(WRAM_ROOM),
                "area": rt.u8(WRAM_AREA),
                "ee": rt.u8(WRAM_LAYER_EE),
                "fall_state": rt.u8(WRAM_FALL_STATE),
                "link_state": rt.u8(WRAM_LINK_STATE),
                "aa1": rt.u8(WRAM_BGSET1),
                "hp": rt.u8(SRAM_CUR_HP),
                "max_hp": rt.u8(SRAM_MAX_HP),
            },
            "pc_trail_tail": pc_trail_entries[-16:],
        }
        report_path.write_text(json.dumps(report_payload, indent=2) + "\n", encoding="utf-8")
        artifacts["report"] = str(report_path)
        hit.artifacts = artifacts
        return artifacts

    @staticmethod
    def _kill_frame_details(cur: FrameSnapshot) -> dict[str, Any]:
        pc = cur.oam_kill_frame_pc
        details: dict[str, Any] = {
            "frame": cur.frame,
            "pc": f"${pc:06X}",
            "shadow_routine": SHADOW_ROUTINE_START <= (pc & 0x7FFFFF) <= SHADOW_ROUTINE_END,
            "addr": f"${cur.oam_kill_frame_addr:04X}",
            "base": f"${cur.oam_kill_frame_base:04X}",
            "size": cur.oam_kill_frame_size,
            "sprite_type": cur.oam_kill_frame_sprite >> 8,
            "sprite_slot": cur.oam_kill_frame_sprite & 0xFF,
            "state": cur.oam_kill_frame_state,
            "e40": cur.oam_kill_frame_e40,
            "sprites": bin(cur.oam_kill_frame_slots & 0xFFFF).count("1"),
            "module": cur.module,
            "room": cur.room,
            "area": cur.area,
        }
        if 0x0800 <= cur.oam_kill_frame_addr < 0x0A00 and cur.oam_kill_frame_size:
            details["slots_past"] = (
                (cur.oam_kill_frame_addr - cur.oam_kill_frame_base) // 4 - cur.oam_kill_frame_size // 4 + 1)
        return details

    @staticmethod
    def _absorb_shadow_details(cur: FrameSnapshot) -> dict[str, Any]:
        return {
            "frame": cur.frame,
            "pc": f"${cur.oam_absorb_shadow_pc:06X}",
            "addr": f"${cur.oam_absorb_shadow_addr:04X}",
            "base": f"${cur.oam_absorb_shadow_base:04X}",
            "size": cur.oam_absorb_shadow_size,
            "window_caller": "$06D251",
            "sprite_type": cur.oam_absorb_shadow_sprite >> 8,
            "sprite_slot": cur.oam_absorb_shadow_sprite & 0xFF,
            "state": cur.oam_absorb_shadow_state,
            "e40": cur.oam_absorb_shadow_e40,
            "sprites": bin(cur.oam_absorb_shadow_slots & 0xFFFF).count("1"),
            "module": cur.module,
            "room": cur.room,
            "area": cur.area,
        }

    def check_runtime(self, rt: Any, stats: Any = None) -> TripwireHit | None:
        """Read current frame state from a LakeSnesRuntime and evaluate tripwires."""
        if self.first_hit is not None:
            return None

        cfg = self.config
        if stats is not None and hasattr(stats, "end_pc"):
            end_pc = int(stats.end_pc)
            wild_pc = int(getattr(stats, "wild_pc", 0))
            spc_wait_ops = int(getattr(stats, "spc_wait_ops", 0))
            active_ops = int(getattr(stats, "active_ops", 0))
            oam_overflow_pc = int(getattr(stats, "oam_overflow_pc", 0))
            oam_overflow_addr = int(getattr(stats, "oam_overflow_addr", 0))
            forced_blank = bool(stats.forced_blank) if hasattr(stats, "forced_blank") else None
            brightness = int(stats.brightness) if hasattr(stats, "brightness") else None
            nmi_sampled = bool(stats.nmi_sampled) if hasattr(stats, "nmi_sampled") else None
            if hasattr(stats, "lag_frame"):
                lag_frame: bool | None = bool(stats.lag_frame) if (nmi_sampled is not False) else False
            else:
                lag_frame = None
        else:
            cpu = rt.cpu_state()
            end_pc = int(cpu["pc"])
            wild_pc = 0
            spc_wait_ops = 0
            active_ops = 0
            oam_overflow_pc = 0
            oam_overflow_addr = 0
            forced_blank = None
            brightness = None
            nmi_sampled = None
            lag_frame = None
        alloc = {
            name: int(getattr(stats, name, 0) or 0)
            for name in (
                "oam_alloc_overrun_pc", "oam_alloc_overrun_addr", "oam_alloc_overrun_base",
                "oam_alloc_overrun_size", "oam_alloc_overlap_base", "oam_alloc_overlap_size",
                "oam_alloc_overlap_with", "oam_alloc_overlap_with_size", "oam_alloc_overlap_sprite",
                "oam_alloc_overrun_sprite", "oam_alloc_overrun_e40", "oam_alloc_overlap_caller",
                "oam_alloc_overlap_with_caller", "oam_alloc_overrun_caller",
                "oam_alloc_overrun_state", "oam_kill_frame_pc", "oam_kill_frame_addr",
                "oam_kill_frame_base", "oam_kill_frame_size", "oam_kill_frame_sprite",
                "oam_kill_frame_e40", "oam_kill_frame_state", "oam_kill_frame_slots",
                "oam_absorb_shadow_pc", "oam_absorb_shadow_addr", "oam_absorb_shadow_base",
                "oam_absorb_shadow_size", "oam_absorb_shadow_sprite", "oam_absorb_shadow_e40",
                "oam_absorb_shadow_state", "oam_absorb_shadow_slots",
            )
        } if stats is not None else {}

        module = rt.u8(WRAM_MODULE)
        sub = rt.u8(WRAM_SUB)
        room = rt.u16(WRAM_ROOM)
        area = rt.u8(WRAM_AREA)

        frame_1a = rt.u8(WRAM_FRAME_1A) if cfg.enable_lag_streak else None

        oam_entries: Sequence[Any] | None = None
        if cfg.enable_offscreen_oam and module in PLAYABLE_MODULES and sub == 0:
            if hasattr(rt, "read_oam_entries"):
                oam_entries = rt.read_oam_entries(only_visible=False)

        indoors: int | None = None
        spriteset: int | None = None
        ow_phase: int | None = None
        sprite_slots: tuple[tuple[int, int, int], ...] | None = None
        sheet_loader: Callable[
            [],
            tuple[Sequence[int | None], Sequence[int] | None, Sequence[int] | None] | None,
        ] | None = None
        if cfg.enable_sprite_sheet_mismatch:
            indoors = rt.u8(WRAM_INDOORS)
            spriteset = rt.u8(WRAM_SPRSET1)
            if module in PLAYABLE_MODULES:
                ow_phase = -1 if indoors else min(rt.u8(SRAM_GAME_STATE), 2)
                sprite_slots = tuple(
                    (k, rt.u8(WRAM_SPR_STATE + k), rt.u8(WRAM_SPR_ID + k))
                    for k in range(SPRITE_SLOT_COUNT)
                )
                sheet_loader = lambda _rt=rt, _ss=spriteset: self._resolve_runtime_sprite_sheets(_rt, _ss)

        input_mask = getattr(rt, "current_input_mask", None)
        snap = FrameSnapshot(
            frame=int(getattr(rt, "frames_run", self.frames_checked + 1)),
            module=module,
            sub=sub,
            room=room,
            area=area,
            pc=end_pc,
            wild_pc=wild_pc,
            spc_wait_ops=spc_wait_ops,
            active_ops=active_ops,
            aa1=rt.u8(WRAM_BGSET1),
            oam_overflow_pc=oam_overflow_pc,
            oam_overflow_addr=oam_overflow_addr,
            **alloc,
            ee=rt.u8(WRAM_LAYER_EE),
            tact_stair=rt.u8(WRAM_TACT_STAIR),
            tact_auto_stair=rt.u8(WRAM_TACT_AUTO_STAIR),
            stair_step=rt.u8(WRAM_STAIR_STEP),
            hdoor=rt.u8(WRAM_HDOOR),
            fall_state=rt.u8(WRAM_FALL_STATE),
            link_state=rt.u8(WRAM_LINK_STATE),
            hp=rt.u8(SRAM_CUR_HP),
            max_hp=rt.u8(SRAM_MAX_HP),
            link_x=rt.u16(WRAM_LINK_X),
            link_y=rt.u16(WRAM_LINK_Y),
            msg_sub=rt.u8(WRAM_MSG_SUB),
            input_mask=int(input_mask) if input_mask is not None else None,
            forced_blank=forced_blank,
            brightness=brightness,
            frame_1a=frame_1a,
            lag_frame=lag_frame,
            nmi_sampled=nmi_sampled,
            oam_entries=oam_entries,
            indoors=indoors,
            spriteset=spriteset,
            ow_phase=ow_phase,
            sprite_slots=sprite_slots,
        )

        hit = self.check_frame(snap, sheet_loader=sheet_loader)
        if hit is not None:
            dump_dir = self.config.dump_dir or getattr(rt, "artifacts_dir", None)
            if dump_dir is not None:
                self.dump_hit_artifacts(rt, hit, Path(dump_dir))
            if self.config.raise_on_hit:
                raise TripwireTriggered(hit)
        return hit


# --- Runner wiring -----------------------------------------------------------
# Runners (lakesnes_gauntlet, campaign_play, campaign_replay) expose
# `--tripwires`; receipts always record whether they were on, and a hit fails
# the run. An empty "last tripwire" column must never read as "clean" when the
# monitor was simply off.


def add_cli_flag(parser: Any) -> None:
    parser.add_argument(
        "--tripwires",
        action="store_true",
        help="Attach runtime tripwires (crash/wild PC/SPC hang/OAM/HP); a hit fails the run",
    )


def make_monitor(enabled: bool, *, dump_dir: Path | None = None) -> TripwireMonitor | None:
    if not enabled:
        return None
    return TripwireMonitor(TripwireConfig(dump_dir=dump_dir))


def receipt_summary(monitor: TripwireMonitor | None) -> dict[str, Any]:
    """Receipt block: `{"tripwires": "off"}` or the on-state with any first hit."""
    if monitor is None:
        return {"tripwires": "off"}
    return {
        "tripwires": "on",
        "frames_checked": monitor.frames_checked,
        "hit": monitor.first_hit.to_dict() if monitor.first_hit is not None else None,
        # Vanilla kill-frame OAM writes: counted, never a run failure.
        OAM_KILL_FRAME_OVERRUN: {
            "count": monitor.oam_kill_frame_count,
            "frames": monitor.oam_kill_frame_frames,
            "first": monitor.oam_kill_frame_first,
            "last": monitor.oam_kill_frame_last,
        },
        # Vanilla absorbable shadow OAM writes (F6c): counted, never a run failure.
        OAM_ABSORB_SHADOW_OVERRUN: {
            "count": monitor.oam_absorb_shadow_count,
            "frames": monitor.oam_absorb_shadow_frames,
            "first": monitor.oam_absorb_shadow_first,
            "last": monitor.oam_absorb_shadow_last,
        },
        # Vanilla Save & Quit returns to the title module: counted, never a run failure.
        SAVE_AND_QUIT_RETURN: {
            "count": monitor.save_and_quit_count,
            "first": monitor.save_and_quit_first,
            "last": monitor.save_and_quit_last,
        },
    }


def tripped(monitor: TripwireMonitor | None) -> bool:
    return monitor is not None and monitor.first_hit is not None
