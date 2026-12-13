#!/usr/bin/env python3
"""Render-vs-emulator BG pixel parity tool with baseline ratchet (L330/L358/L367/L381/L391/L418/L449).

Compares `oracle-render` reference PNGs against emulator BG frames
(OBJ sprites and BG3 HUD hidden, camera-aligned), computes per-room / per-map
mismatch percentages and diff heatmaps, and classifies every mismatch into:

  - match                (within pixel/percentage threshold)
  - expected             (live tile/palette animation, or verified PPU HDMA/lighting tint)
  - needs_review         (overlay or dark-lamp area flagged for manual review; never auto-passed)
  - editor_render_wrong  (palette mismatch or missing sheet/tile override in z3ed)
  - rom_graphics_wrong   (forced blank, black-box tiles, blank VRAM/CGRAM, scrambled tiles)

AGENTS.md graphical qualification rule:
  Live `--rom` LakeSnes captures inject SRAM/WRAM state (`DEFAULT_POST_INTRO_KALYXO`)
  and trigger direct module transitions (`$10=$05`/`$08`, or `--allow-room-warp`
  sub `$15` with sprites visible). Those captures are ALWAYS labelled
  `entry_mode = "diagnostic_injected"` (`diagnostic_only = True`,
  `baseline_eligible = False`), record every injected write in per-target JSON,
  and are STRICTLY EXCLUDED from `--write-baseline` / baseline validation.
  `--write-baseline` refuses `--pairs-json` input outright (exit nonzero, nothing
  written) until a real cold-boot capture mode exists in this tool.
  Baseline eligibility uses a strict allow-list (`QUALIFYING_ENTRY_MODES`):
  only `entry_mode = "cold_boot_earned"` records carrying a valid non-zero
  64-hex `rom_sha256` and an existing `input_tape` file (or contact-sheet
  `tape_path` alias, resolved against `base_dir` only for relative paths and
  matching `tape_sha256` when provided) qualify, and any non-empty
  baseline requires top-level `emulator_proof == "cold_boot_earned"` and no
  truthy `stub` flag. `--pairs-json` rows default to non-qualifying
  `entry_mode = "unverified_offline"`.
  Overworld `--phase` is recorded as provenance only (`overworld_phase_applies_to
  = "sprite_markers_only"`, since z3ed phase filters sprite markers, not tiles/palettes).

Supports a fail-closed `--baseline` / `--write-baseline` ratchet, offline
`--pairs-json` comparison (zero emulator), and ALTTP ROM-font 4-panel >=2x
(>=768 px per panel) sheets for the worst mismatches.

Read-only with respect to ROMs: never mutates ROM files or savestates.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

from PIL import Image, ImageChops, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/QA", "Scripts/QA/gfx_review", "Scripts/Tools"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import native_frame  # noqa: E402  # Imported per L330; do not edit native_frame.py
import rom_font_draw  # noqa: E402
import vsig  # noqa: E402

SCHEMA_REPORT = "oracle.render_parity_report.v1"
SCHEMA_BASELINE = "oracle.render_parity_baseline.v1"

SNES_FRAME_W = 256
SNES_FRAME_H = 224
CELL_SIZE = 8

DEFAULT_PIXEL_THRESHOLD = 8  # Absorbs 5-bit BGR555 -> 8-bit rounding deltas (max 7)
DEFAULT_MATCH_THRESHOLD_PCT = 0.25
DEFAULT_TOLERANCE_PCT = 0.5
DEFAULT_ALIGN_WINDOW = 8
DEFAULT_ANIM_GAP_FRAMES = 16
DEFAULT_TOP_SHEETS = 3

# PPU TM ($7E001C) / TS ($7E001D) layer enable bits
TM_BG3_HUD_BIT = 0x04
TM_OBJ_SPRITE_BIT = 0x10
TM_HIDE_SPRITES_AND_HUD_MASK = TM_BG3_HUD_BIT | TM_OBJ_SPRITE_BIT  # 0x14

# WRAM / SRAM addresses (matching Scripts/QA/lakesnes_gauntlet.py & tripwires.py)
WRAM_MODULE = 0x7E0010
WRAM_SUB = 0x7E0011
WRAM_BRIGHT = 0x7E0013
WRAM_TMQ = 0x7E001C
WRAM_TSQ = 0x7E001D
WRAM_AREA = 0x7E008A
WRAM_OVERLAY = 0x7E008C
WRAM_ROOM = 0x7E00A0
WRAM_BG1H = 0x7E00E0
WRAM_BG2H = 0x7E00E2
WRAM_BG1V = 0x7E00E6
WRAM_BG2V = 0x7E00E8
WRAM_DARKLAMP = 0x7E0458
SRAM_GAME_STATE = 0x7EF3C5

# ROM table PC offsets (matching campaign_motor.py, ow_metrics.py, check_overworld_seams.py)
EXPANDED_ENTRANCE_SIG_PC = 0x01599F
EXPANDED_ENTRANCE_SIG = b"\x22\x08\xF0\x0F\xBD\x00\x80"
EXPANDED_ENTRANCE_ROOMS_PC = 0x078000
EXPANDED_ENTRANCE_COUNT = 255
VANILLA_ENTRANCE_ROOMS_PC = 0x014813
VANILLA_ENTRANCE_COUNT = 133

PC_OW_EXIT_ROOM = 0x015D8A
PC_OW_EXIT_AREA = 0x015E28
PC_OW_EXIT_Y = 0x016051
PC_OW_EXIT_X = 0x0160EF
OW_EXIT_COUNT = 0x4F

PC_ZS_VERSION = 0x140145
PC_ZS_PARENT_EXPANDED = 0x140998
PC_ZS_AREA_SIZE = 0x01788D
PC_VANILLA_LARGE_AREA = 0x012844

# Scawful-only Fortress space (excluded from default target sets)
FORTRESS_OW_MAPS: frozenset[int] = frozenset({0x4B, 0x4C, 0x53, 0x54, 0x9C})
FORTRESS_ROOMS: frozenset[int] = frozenset({
    0x7B, 0x7C, 0x7D,
    0x8B, 0x8C, 0x8D,
    0x9B, 0x9C, 0x9D,
})

# 10 curated real-entrance dungeon rooms (Scripts/QA/stop_saves.py:350-353; excludes FORT)
DEFAULT_ROOMS: tuple[int, ...] = (
    0x04A,  # D1 Mushroom Grotto
    0x05F,  # D2 Tail Palace
    0x056,  # D3 Kalyxo Castle
    0x0CA,  # S1 Shrine of Wisdom
    0x028,  # D4 Zora Temple
    0x0DB,  # D5 Glacia Estate
    0x084,  # S2 Shrine of Power
    0x098,  # D6 Goron Mines
    0x0D6,  # D7 Dread Galleon
    0x090,  # D8 Aether Spire
)

KNOWN_DUNGEON_ENTRANCES: dict[int, int] = {
    0x04A: 0x26,
    0x05F: 0x15,
    0x056: 0x28,
    0x0CA: 0x81,
    0x028: 0x25,
    0x0DB: 0x34,
    0x084: 0x09,
    0x098: 0x27,
    0x0D6: 0x35,
    0x053: 0x0C,
    0x090: 0x29,
}

# 10 curated non-Fortress overworld screens (Light World + Eon Abyss; Scenarios + Decisions)
DEFAULT_MAPS: tuple[int, ...] = (
    0x00,  # Toto Ranch
    0x0B,  # Kalyxo Castle
    0x0E,  # Church / Sanctuary
    0x11,  # Ranch Path
    0x23,  # Wayward / Kalyxo Village
    0x30,  # Kalyxo Docks
    0x33,  # Link's House
    0x36,  # Red Rock / Goron Mines Forecourt
    0x40,  # Eon Abyss NW
    0x63,  # Eon Abyss Windmill
)

KNOWN_OW_EXITS: dict[int, int] = {
    0x00: 0x0003,
    0x11: 0x0008,
    0x23: 0x00FE,
    0x30: 0x00FD,
    0x33: 0x0104,
    0x40: 0x0020,
    0x63: 0x00C9,
}

# Baseline qualification allow-list (AGENTS.md + L367 + L381 + L391 + L418 + L449):
# Only cold-boot earned captures carrying a non-zero 64-hex ROM SHA-256 and an
# existing input_tape file (or contact-sheet tape_path alias, resolved against
# base_dir only for relative paths and matching tape_sha256 when provided) may
# populate or pass validation in graphical qualification baselines.
DIAGNOSTIC_ENTRY_MODE = "diagnostic_injected"
UNVERIFIED_OFFLINE_ENTRY_MODE = "unverified_offline"
QUALIFYING_ENTRY_MODE = "cold_boot_earned"
QUALIFYING_ENTRY_MODES: frozenset[str] = frozenset({QUALIFYING_ENTRY_MODE})
OVERWORLD_PHASE_APPLIES_TO = "sprite_markers_only"
_HEX_DIGITS: frozenset[str] = frozenset("0123456789abcdefABCDEF")
_ZERO_SHA256 = "0" * 64

CLASSIFICATION_SEVERITY: dict[str, int] = {
    "match": 0,
    "expected": 1,
    "needs_review": 2,
    "editor_render_wrong": 3,
    "rom_graphics_wrong": 4,
}
VALID_CLASSIFICATIONS: frozenset[str] = frozenset(CLASSIFICATION_SEVERITY.keys())
FAILING_CLASSIFICATIONS: frozenset[str] = frozenset({
    "needs_review",
    "editor_render_wrong",
    "rom_graphics_wrong",
})

_NEAREST = getattr(Image, "Resampling", Image).NEAREST


# ---------------------------------------------------------------------------
# Formatting & Parsing Helpers
# ---------------------------------------------------------------------------

def format_target_id(kind: str, target_id: int) -> str:
    return f"0x{target_id:03X}" if kind == "room" else f"0x{target_id:02X}"


def format_target_key(kind: str, target_id: int) -> str:
    return f"{kind}:{format_target_id(kind, target_id)}"


def game_state_to_phase(game_state: int) -> int:
    """Map ALTTP/Oracle SRAM_GAME_STATE ($7EF3C5) to z3ed overworld --phase (0, 1, or 2)."""
    if game_state <= 0:
        return 0
    if game_state == 1:
        return 1
    return 2


def _format_injected_writes(writes: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Format RAM/SRAM injection writes for per-target JSON provenance."""
    out: list[dict[str, str]] = []
    for w in writes:
        if not isinstance(w, dict):
            continue
        if "addr" in w and "value" in w:
            addr = int(w["addr"])
            val = int(w["value"])
            entry = {"addr": f"0x{addr:06X}", "value": f"0x{val:02X}"}
            if "reason" in w:
                entry["reason"] = str(w["reason"])
            out.append(entry)
        else:
            out.append({str(k): str(v) for k, v in w.items()})
    return out


def _normalize_sha256(value: Any) -> str | None:
    """Return lowercase non-zero 64-char hex SHA-256 digest, or None if invalid/all-zero."""
    if not isinstance(value, str):
        return None
    tok = value.strip()
    if len(tok) != 64 or not all(ch in _HEX_DIGITS for ch in tok):
        return None
    digest = tok.lower()
    if digest == _ZERO_SHA256:
        return None
    return digest


def _normalize_input_tape(value: Any) -> str | None:
    """Return stripped non-empty input_tape path string, or None if missing/blank."""
    if isinstance(value, Path):
        value = str(value)
    if not isinstance(value, str):
        return None
    tok = value.strip()
    return tok if tok else None


def _extract_input_tape(mapping: dict[str, Any]) -> tuple[Any, str]:
    """Read input_tape or contact-sheet alias tape_path, failing closed on conflict.

    sprite_contact_sheet.py writes "tape_path" (+ "tape_sha256") in manifest
    entries whereas render_parity.py uses "input_tape". Returns (raw_tape, error).
    """
    raw_in = mapping.get("input_tape")
    raw_al = mapping.get("tape_path")
    if raw_in is None:
        return raw_al, ""
    if raw_al is None:
        return raw_in, ""
    norm_in = _normalize_input_tape(raw_in)
    norm_al = _normalize_input_tape(raw_al)
    if norm_in is not None and norm_al is not None:
        if norm_in == norm_al:
            return norm_in, ""
        return None, f"conflicting input_tape={norm_in!r} and tape_path={norm_al!r}"
    if norm_in is not None and isinstance(raw_al, str):
        return norm_in, ""
    if norm_al is not None and isinstance(raw_in, str):
        return norm_al, ""
    if norm_in is None and norm_al is None and isinstance(raw_in, str) and isinstance(raw_al, str):
        return "", ""
    return None, f"conflicting input_tape={raw_in!r} and tape_path={raw_al!r}"


def _is_existing_file(path: Path) -> bool:
    """Return True iff path points to an existing regular file."""
    try:
        return path.is_file()
    except (OSError, ValueError):
        return False


def _resolve_input_tape_path(
    raw_tape: str,
    *,
    base_dir: Path | None = None,
) -> Path | None:
    """Resolve an input_tape path to an existing file (absolute or base_dir-relative only).

    Relative paths never fall back to the process working directory or REPO_ROOT;
    callers must supply base_dir (e.g. the baseline or manifest directory) to
    resolve a relative tape path.
    """
    try:
        p = Path(raw_tape).expanduser()
    except (OSError, ValueError, RuntimeError):
        return None
    if p.is_absolute():
        return p if _is_existing_file(p) else None
    if base_dir is None:
        return None
    cand = base_dir / p
    return cand if _is_existing_file(cand) else None


def _verify_input_tape_evidence(
    raw_tape: Any,
    raw_tape_sha256: Any = None,
    *,
    base_dir: Path | None = None,
) -> tuple[str | None, str | None, str]:
    """Verify input_tape exists on disk and matches tape_sha256 when provided.

    Returns (normalized_tape_str, actual_tape_sha256, error_reason).
    On success, error_reason is "" and actual_tape_sha256 is the lowercase
    SHA-256 hex digest of the tape file bytes (matching
    Scripts/QA/sprite_contact_sheet.py:2111,2470,2642-2643).
    """
    norm_tape = _normalize_input_tape(raw_tape)
    if norm_tape is None:
        return None, None, "missing input_tape"
    tape_path = _resolve_input_tape_path(norm_tape, base_dir=base_dir)
    if tape_path is None:
        try:
            is_abs = Path(norm_tape).expanduser().is_absolute()
        except (OSError, ValueError, RuntimeError):
            is_abs = False
        if not is_abs and base_dir is None:
            return None, None, f"relative input_tape requires base_dir: {norm_tape!r}"
        if not is_abs and base_dir is not None:
            return None, None, f"input_tape does not exist relative to {base_dir}: {norm_tape!r}"
        return None, None, f"input_tape does not exist: {norm_tape!r}"
    try:
        actual_sha = sha256_file(tape_path)
    except OSError as exc:
        return None, None, f"failed to read input_tape {norm_tape!r}: {exc}"
    if raw_tape_sha256 is not None:
        expected_sha = _normalize_sha256(raw_tape_sha256)
        if expected_sha is None:
            return (
                None,
                None,
                f"invalid tape_sha256={raw_tape_sha256!r} (expected non-zero 64-hex SHA-256)",
            )
        if actual_sha != expected_sha:
            return (
                None,
                None,
                f"tape_sha256 mismatch for {norm_tape!r}: "
                f"expected {expected_sha}, got {actual_sha}",
            )
    return norm_tape, actual_sha, ""


def _is_truthy_flag(value: Any) -> bool:
    """Return True for any truthy flag value, including non-blank strings like 'true'."""
    if isinstance(value, str):
        return bool(value.strip())
    return bool(value)


def _has_injected_writes(value: Any) -> bool:
    """Return True if injected_writes carries any non-empty payload (list, tuple, dict, str, etc.)."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) > 0
    return bool(value)


def _normalize_injected_writes(value: Any) -> Any:
    """Normalize injected_writes for record storage without dropping non-list truthy payloads."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str):
        return value.strip()
    return value


def _is_non_qualifying_record(
    rec: dict[str, Any],
    *,
    report_rom_sha256: Any = None,
    base_dir: Path | None = None,
) -> tuple[bool, str]:
    """Return (True, reason) unless a target record satisfies the baseline allow-list.

    Allow-list contract (AGENTS.md + L367 + L381 + L391 + L418 + L449):
      - entry_mode must be in QUALIFYING_ENTRY_MODES ("cold_boot_earned")
      - must not be flagged diagnostic_only (any truthy value incl. truthy string),
        baseline_eligible=False, sprites_hidden=False, native_frame_fallback,
        non-qualifying capture_mechanism / emulator_proof, or carry any non-empty
        injected_writes (list, tuple, dict, string, or truthy payload)
      - must carry a valid non-zero 64-hex rom_sha256 (matching report_rom_sha256 when both set)
      - must carry an input_tape (or contact-sheet tape_path) pointing to an
        existing file (absolute or base_dir-relative only; matching tape_sha256
        when provided; conflicting input_tape and tape_path refused)
    """
    raw_mode = rec.get("entry_mode")
    if not isinstance(raw_mode, str) or raw_mode not in QUALIFYING_ENTRY_MODES:
        return True, f"entry_mode={raw_mode!r} not in allow-list {sorted(QUALIFYING_ENTRY_MODES)}"
    if _is_truthy_flag(rec.get("diagnostic_only")):
        return True, f"diagnostic_only={rec.get('diagnostic_only')!r}"
    if rec.get("baseline_eligible") is False:
        return True, "baseline_eligible=False"
    if rec.get("sprites_hidden") is False:
        return True, "sprites_hidden=False"
    raw_mech = rec.get("capture_mechanism")
    if raw_mech is not None and (not isinstance(raw_mech, str) or raw_mech not in QUALIFYING_ENTRY_MODES):
        return True, f"capture_mechanism={raw_mech!r} not qualifying"
    raw_rec_proof = rec.get("emulator_proof")
    if raw_rec_proof is not None and (not isinstance(raw_rec_proof, str) or raw_rec_proof != QUALIFYING_ENTRY_MODE):
        return True, f"emulator_proof={raw_rec_proof!r} not qualifying"
    injected = rec.get("injected_writes")
    if _has_injected_writes(injected):
        return True, f"injected_writes non-empty ({type(injected).__name__})"
    meta = rec.get("runtime_meta")
    if isinstance(meta, dict):
        if meta.get("native_frame_fallback"):
            return True, "native_frame_fallback=True"
        if meta.get("sprites_hidden") is False:
            return True, "sprites_hidden=False"

    raw_rec_sha = rec.get("rom_sha256")
    rec_sha = _normalize_sha256(raw_rec_sha) if raw_rec_sha is not None else None
    if raw_rec_sha is not None and rec_sha is None:
        return True, f"invalid rom_sha256={raw_rec_sha!r} (expected non-zero 64-hex SHA-256)"
    rep_sha = _normalize_sha256(report_rom_sha256) if report_rom_sha256 is not None else None
    if report_rom_sha256 is not None and rep_sha is None:
        return True, f"invalid report rom_sha256={report_rom_sha256!r} (expected non-zero 64-hex SHA-256)"
    if rec_sha is not None and rep_sha is not None and rec_sha != rep_sha:
        return True, f"rom_sha256 mismatch ({rec_sha[:12]} != {rep_sha[:12]})"
    if (rec_sha or rep_sha) is None:
        return True, "missing valid non-zero 64-hex rom_sha256"

    raw_tape, tape_conflict = _extract_input_tape(rec)
    if tape_conflict:
        return True, tape_conflict
    _norm_tape, _actual_tape_sha, tape_err = _verify_input_tape_evidence(
        raw_tape,
        rec.get("tape_sha256"),
        base_dir=base_dir,
    )
    if tape_err:
        return True, tape_err
    return False, ""


def parse_hex_int(raw: str) -> int:
    tok = raw.strip()
    if not tok:
        raise ValueError("Empty numeric token")
    if tok.startswith("$"):
        return int(tok[1:], 16)
    if tok.lower().startswith("0x"):
        return int(tok, 16)
    return int(tok, 16)


def parse_id_list(
    raw: str | None,
    *,
    kind: str,
    max_id: int,
    default_ids: tuple[int, ...],
) -> list[int]:
    """Parse comma/space-separated hex IDs, ranges (0x20-0x23), or 'default10'."""
    if raw is None:
        return []
    text = raw.strip()
    if not text or text.lower() == "none":
        return []
    out: list[int] = []
    seen: set[int] = set()
    for part in text.replace(" ", ",").split(","):
        tok = part.strip()
        if not tok:
            continue
        low = tok.lower()
        if low in ("default", "default10"):
            vals = list(default_ids)
        elif "-" in tok and not tok.startswith("-"):
            lo_s, hi_s = tok.split("-", 1)
            lo = parse_hex_int(lo_s)
            hi = parse_hex_int(hi_s)
            if hi < lo:
                raise ValueError(f"Invalid {kind} range '{tok}': end < start")
            vals = list(range(lo, hi + 1))
        else:
            vals = [parse_hex_int(tok)]
        for val in vals:
            if not (0 <= val <= max_id):
                raise ValueError(
                    f"{kind} id 0x{val:X} out of valid range 0x0..0x{max_id:X}"
                )
            if val not in seen:
                seen.add(val)
                out.append(val)
    return out


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_int_mapping(path: Path | None) -> dict[int, int]:
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return {parse_hex_int(str(k)): parse_hex_int(str(v)) for k, v in data.items()}


# ---------------------------------------------------------------------------
# Read-Only ROM Table & Coordinate Resolvers
# ---------------------------------------------------------------------------

def read_dungeon_entrance_table(rom: bytes) -> dict[int, list[int]]:
    """Map room_id -> sorted list of direct entrance IDs from ROM bytes."""
    expanded = (
        len(rom) >= EXPANDED_ENTRANCE_SIG_PC + len(EXPANDED_ENTRANCE_SIG)
        and rom[EXPANDED_ENTRANCE_SIG_PC:EXPANDED_ENTRANCE_SIG_PC + len(EXPANDED_ENTRANCE_SIG)]
        == EXPANDED_ENTRANCE_SIG
    )
    table_pc = EXPANDED_ENTRANCE_ROOMS_PC if expanded else VANILLA_ENTRANCE_ROOMS_PC
    count = EXPANDED_ENTRANCE_COUNT if expanded else VANILLA_ENTRANCE_COUNT
    if len(rom) < table_pc + 2:
        return {}
    max_entries = min(count, (len(rom) - table_pc) // 2)
    by_room: dict[int, list[int]] = {}
    for eid in range(max_entries):
        room = int.from_bytes(rom[table_pc + eid * 2:table_pc + eid * 2 + 2], "little")
        if room == 0xFFFF or room > 0x03FF:
            continue
        by_room.setdefault(room, []).append(eid)
    return by_room


def resolve_room_entrance(
    rom: bytes,
    room_id: int,
    *,
    overrides: dict[int, int] | None = None,
) -> tuple[int | None, str]:
    """Resolve a direct entrance ID for a dungeon room from ROM tables."""
    if overrides and room_id in overrides:
        return overrides[room_id], "override"
    by_room = read_dungeon_entrance_table(rom)
    if by_room:
        cands = by_room.get(room_id, [])
        if cands:
            preferred = KNOWN_DUNGEON_ENTRANCES.get(room_id)
            if preferred is not None and preferred in cands:
                return preferred, "rom_entrance_table"
            return cands[0], "rom_entrance_table"
        return None, "none"
    if room_id in KNOWN_DUNGEON_ENTRANCES:
        return KNOWN_DUNGEON_ENTRANCES[room_id], "known_table"
    return None, "none"


def read_overworld_exit_table(rom: bytes) -> dict[int, list[dict[str, int]]]:
    """Read ALTTP/Oracle overworld exit rows grouped by destination area ID."""
    if len(rom) < PC_OW_EXIT_X + OW_EXIT_COUNT * 2:
        return {}
    by_area: dict[int, list[dict[str, int]]] = {}
    for idx in range(OW_EXIT_COUNT):
        via_room = int.from_bytes(
            rom[PC_OW_EXIT_ROOM + idx * 2:PC_OW_EXIT_ROOM + idx * 2 + 2], "little"
        )
        area = rom[PC_OW_EXIT_AREA + idx]
        y_pos = int.from_bytes(
            rom[PC_OW_EXIT_Y + idx * 2:PC_OW_EXIT_Y + idx * 2 + 2], "little"
        )
        x_pos = int.from_bytes(
            rom[PC_OW_EXIT_X + idx * 2:PC_OW_EXIT_X + idx * 2 + 2], "little"
        )
        if via_room == 0xFFFF or area >= 0xC0:
            continue
        by_area.setdefault(area, []).append({
            "exit_id": idx,
            "via_room": via_room,
            "area": area,
            "x": x_pos,
            "y": y_pos,
        })
    return by_area


def resolve_overworld_parent_and_size(rom: bytes, map_id: int) -> tuple[int, int]:
    """Return (parent_id, size_code) where size_code: 0=Small, 1=Large, 2=Wide, 3=Tall."""
    zs_ver = rom[PC_ZS_VERSION] if PC_ZS_VERSION < len(rom) else 0
    if map_id < 0xA0:
        if zs_ver != 0xFF and zs_ver >= 3 and PC_ZS_PARENT_EXPANDED + map_id < len(rom):
            parent = rom[PC_ZS_PARENT_EXPANDED + map_id]
            if parent >= 0xC0:
                parent = map_id
        else:
            parent = map_id
        if zs_ver != 0xFF and zs_ver >= 3 and PC_ZS_AREA_SIZE + parent < len(rom):
            sz = rom[PC_ZS_AREA_SIZE + parent]
            if sz not in (0, 1, 2, 3):
                sz = 0
        elif parent < 0x80 and PC_VANILLA_LARGE_AREA + (parent & 0x3F) < len(rom):
            sz = 1 if rom[PC_VANILLA_LARGE_AREA + (parent & 0x3F)] != 0 else 0
        else:
            sz = 0
        return parent, sz
    return map_id, 0


def resolve_map_exit(
    rom: bytes,
    map_id: int,
    *,
    overrides: dict[int, int] | None = None,
) -> tuple[int | None, int, str]:
    """Resolve (via_room, expected_area, source) for an overworld exit table lookup."""
    if overrides and map_id in overrides:
        return overrides[map_id], map_id, "override"
    by_area = read_overworld_exit_table(rom)
    if by_area:
        direct = by_area.get(map_id, [])
        if direct:
            preferred = KNOWN_OW_EXITS.get(map_id)
            if preferred is not None:
                for row in direct:
                    if row["via_room"] == preferred:
                        return preferred, map_id, "rom_exit_table"
            return direct[0]["via_room"], map_id, "rom_exit_table"
        parent, _sz = resolve_overworld_parent_and_size(rom, map_id)
        if parent != map_id and parent in by_area:
            return by_area[parent][0]["via_room"], parent, "rom_exit_table_parent"
        return None, map_id, "none"
    if map_id in KNOWN_OW_EXITS:
        return KNOWN_OW_EXITS[map_id], map_id, "known_table"
    return None, map_id, "none"


def compute_expected_crop_origin(
    kind: str,
    target_id: int,
    cam_x: int,
    cam_y: int,
    render_size: tuple[int, int],
    frame_size: tuple[int, int] = (SNES_FRAME_W, SNES_FRAME_H),
    *,
    parent_id: int | None = None,
) -> dict[str, Any]:
    """Map 16-bit WRAM camera coordinates into (x, y) inside the oracle-render PNG."""
    rw, rh = render_size
    fw, fh = frame_size
    max_x = max(0, rw - fw)
    max_y = max(0, rh - fh)

    if kind == "room":
        bx = (target_id & 0x0F) << 9
        by = (target_id & 0xF0) << 5
        raw_x = cam_x - bx
        raw_y = cam_y - by
    else:
        origin_area = parent_id if parent_id is not None else target_id
        ox_world = (origin_area & 0x07) * 512
        oy_world = ((origin_area & 0x3F) >> 3) * 512
        raw_x = cam_x - ox_world
        raw_y = cam_y - oy_world
        if (
            (raw_x < 0 or raw_x > max_x or raw_y < 0 or raw_y > max_y)
            and origin_area != target_id
            and rw <= 512
            and rh <= 512
        ):
            alt_x = cam_x - ((target_id & 0x07) * 512)
            alt_y = cam_y - (((target_id & 0x3F) >> 3) * 512)
            if 0 <= alt_x <= max_x and 0 <= alt_y <= max_y:
                raw_x, raw_y = alt_x, alt_y

    clamped_x = max(0, min(max_x, raw_x))
    clamped_y = max(0, min(max_y, raw_y))
    return {
        "x": clamped_x,
        "y": clamped_y,
        "raw_x": raw_x,
        "raw_y": raw_y,
        "clamped": (clamped_x != raw_x or clamped_y != raw_y),
    }


# ---------------------------------------------------------------------------
# Image Alignment, Pixel Comparison & Heatmap
# ---------------------------------------------------------------------------

def _rgb_mae(img_a: Image.Image, img_b: Image.Image) -> float:
    """Fast C-level mean absolute RGB channel error via ImageChops + histogram."""
    diff = ImageChops.difference(img_a, img_b)
    hist = diff.histogram()
    total = 0
    for idx, count in enumerate(hist):
        if count:
            total += (idx & 0xFF) * count
    denom = float(img_a.size[0] * img_a.size[1] * 3)
    return total / denom if denom > 0 else 0.0


def align_render_to_emu(
    render_img: Image.Image,
    emu_img: Image.Image,
    expected_origin: tuple[int, int],
    *,
    align_window: int = DEFAULT_ALIGN_WINDOW,
    crop_top: int = 0,
) -> tuple[Image.Image, Image.Image, dict[str, Any]]:
    """Crop oracle-render PNG to match emulator frame, with bounded PPU shift search."""
    render_rgb = render_img.convert("RGB")
    emu_rgb = emu_img.convert("RGB")
    ew, eh = emu_rgb.size
    if crop_top > 0:
        if crop_top >= eh:
            raise ValueError(f"crop_top={crop_top} >= emulator frame height {eh}")
        emu_cmp = emu_rgb.crop((0, crop_top, ew, eh))
    else:
        emu_cmp = emu_rgb
    cw, ch = emu_cmp.size
    rw, rh = render_rgb.size
    if rw < cw or rh < ch:
        raise ValueError(
            f"Render image ({rw}x{rh}) is smaller than emulator frame ({cw}x{ch})"
        )

    ex = max(0, min(rw - cw, expected_origin[0]))
    ey = max(0, min(rh - ch, expected_origin[1] + crop_top))

    base_crop = render_rgb.crop((ex, ey, ex + cw, ey + ch))
    base_mae = _rgb_mae(base_crop, emu_cmp)
    best_dx, best_dy = 0, 0
    best_mae = base_mae
    best_crop = base_crop

    if align_window > 0 and (rw > cw or rh > ch):
        for dy in range(-align_window, align_window + 1):
            ny = ey + dy
            if ny < 0 or ny + ch > rh:
                continue
            for dx in range(-align_window, align_window + 1):
                if dx == 0 and dy == 0:
                    continue
                nx = ex + dx
                if nx < 0 or nx + cw > rw:
                    continue
                cand = render_rgb.crop((nx, ny, nx + cw, ny + ch))
                mae = _rgb_mae(cand, emu_cmp)
                if mae < best_mae:
                    best_mae = mae
                    best_dx = dx
                    best_dy = dy
                    best_crop = cand
        # Keep (0, 0) unless a shifted crop improves MAE meaningfully.
        if (best_dx != 0 or best_dy != 0) and not (
            best_mae < base_mae - 0.5 and best_mae < base_mae * 0.98
        ):
            best_dx, best_dy = 0, 0
            best_mae = base_mae
            best_crop = base_crop

    return best_crop, emu_cmp, {
        "expected_x": ex,
        "expected_y": ey,
        "origin_x": ex + best_dx,
        "origin_y": ey + best_dy,
        "dx": best_dx,
        "dy": best_dy,
        "crop_top": crop_top,
        "base_mae": round(base_mae, 4),
        "aligned_mae": round(best_mae, 4),
    }


def _directional_recolor_score(
    src: list[tuple[int, int, int]],
    dst: list[tuple[int, int, int]],
) -> float:
    if not src:
        return 0.0
    buckets: dict[tuple[int, int, int], dict[tuple[int, int, int], int]] = {}
    for s_val, d_val in zip(src, dst):
        counts = buckets.get(s_val)
        if counts is None:
            buckets[s_val] = {d_val: 1}
        else:
            counts[d_val] = counts.get(d_val, 0) + 1
    matched = sum(max(counts.values()) for counts in buckets.values())
    return matched / float(len(src))


def _is_consistent_recolor(
    a: list[tuple[int, int, int]],
    b: list[tuple[int, int, int]],
) -> float:
    return min(_directional_recolor_score(a, b), _directional_recolor_score(b, a))


def _cell_edge_rate(cell_q: list[tuple[int, int, int]]) -> float:
    """Fraction of 4-neighbor pixel pairs inside an 8x8 cell that change color."""
    transitions = 0
    for row in range(8):
        base = row * 8
        for col in range(7):
            if cell_q[base + col] != cell_q[base + col + 1]:
                transitions += 1
    for row in range(7):
        base = row * 8
        nxt = (row + 1) * 8
        for col in range(8):
            if cell_q[base + col] != cell_q[nxt + col]:
                transitions += 1
    return transitions / 112.0


@dataclass
class FrameComparison:
    width: int
    height: int
    pixel_threshold: int
    total_pixels: int
    mismatched_pixels: int
    mismatch_pct: float
    mean_abs_diff: float
    animated_pixels: int
    animated_mismatched_pixels: int
    animated_share: float
    non_animated_mismatch_pct: float
    emu_black_ratio: float
    render_nonblack_ratio: float
    mismatched_cells: int
    nontrivial_mismatched_cells: int
    shape_matched_cells: int
    shape_match_ratio: float
    emu_black_box_cells: int
    emu_scramble_cells: int
    uniform_tint_mean_rgb: list[float]
    uniform_tint_shift: float
    uniform_tint_mad: float
    worst_box: list[int]
    worst_box_mismatched_pixels: int
    diff_max_bytes: bytearray = field(repr=False)
    anim_mask_bytes: bytearray = field(repr=False)

    def to_metrics_dict(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "height": self.height,
            "pixel_threshold": self.pixel_threshold,
            "total_pixels": self.total_pixels,
            "mismatched_pixels": self.mismatched_pixels,
            "mismatch_pct": round(self.mismatch_pct, 4),
            "mean_abs_diff": round(self.mean_abs_diff, 4),
            "animated_pixels": self.animated_pixels,
            "animated_mismatched_pixels": self.animated_mismatched_pixels,
            "animated_share": round(self.animated_share, 4),
            "non_animated_mismatch_pct": round(self.non_animated_mismatch_pct, 4),
            "emu_black_ratio": round(self.emu_black_ratio, 4),
            "render_nonblack_ratio": round(self.render_nonblack_ratio, 4),
            "mismatched_cells": self.mismatched_cells,
            "nontrivial_mismatched_cells": self.nontrivial_mismatched_cells,
            "shape_matched_cells": self.shape_matched_cells,
            "shape_match_ratio": round(self.shape_match_ratio, 4),
            "emu_black_box_cells": self.emu_black_box_cells,
            "emu_scramble_cells": self.emu_scramble_cells,
            "uniform_tint_mean_rgb": [round(v, 2) for v in self.uniform_tint_mean_rgb],
            "uniform_tint_shift": round(self.uniform_tint_shift, 2),
            "uniform_tint_mad": round(self.uniform_tint_mad, 2),
            "worst_box": list(self.worst_box),
            "worst_box_mismatched_pixels": self.worst_box_mismatched_pixels,
        }


def compare_aligned_frames(
    render_crop: Image.Image,
    emu_crop: Image.Image,
    *,
    emu_t1_crop: Image.Image | None = None,
    pixel_threshold: int = DEFAULT_PIXEL_THRESHOLD,
) -> FrameComparison:
    """Compute pixel-level and 8x8-cell parity metrics between two aligned RGB frames."""
    r_img = render_crop.convert("RGB")
    e_img = emu_crop.convert("RGB")
    if r_img.size != e_img.size:
        raise ValueError(f"Frame size mismatch: render={r_img.size}, emu={e_img.size}")
    w, h = r_img.size
    total_pixels = w * h

    r_bytes = r_img.tobytes()
    e_bytes = e_img.tobytes()
    e1_bytes: bytes | None = None
    if emu_t1_crop is not None:
        e1_img = emu_t1_crop.convert("RGB")
        if e1_img.size != (w, h):
            raise ValueError(
                f"Animation frame size mismatch: t0={(w, h)}, t1={e1_img.size}"
            )
        e1_bytes = e1_img.tobytes()

    diff_max = bytearray(total_pixels)
    anim_mask = bytearray(total_pixels)

    mismatched_pixels = 0
    animated_pixels = 0
    animated_mismatched_pixels = 0
    emu_black_pixels = 0
    render_nonblack_pixels = 0
    sum_abs_diff = 0

    static_deltas: list[tuple[int, int, int]] = []
    sum_dr = 0
    sum_dg = 0
    sum_db = 0

    for i in range(total_pixels):
        b = i * 3
        rr, rg, rb = r_bytes[b], r_bytes[b + 1], r_bytes[b + 2]
        er, eg, eb = e_bytes[b], e_bytes[b + 1], e_bytes[b + 2]

        if er <= 8 and eg <= 8 and eb <= 8:
            emu_black_pixels += 1
        if rr > 24 or rg > 24 or rb > 24:
            render_nonblack_pixels += 1

        dr = er - rr
        dg = eg - rg
        db = eb - rb
        adr = -dr if dr < 0 else dr
        adg = -dg if dg < 0 else dg
        adb = -db if db < 0 else db
        sum_abs_diff += adr + adg + adb
        mx = adr if adr >= adg else adg
        if adb > mx:
            mx = adb
        diff_max[i] = mx

        is_anim = False
        if e1_bytes is not None:
            a_r = abs(e1_bytes[b] - er)
            a_g = abs(e1_bytes[b + 1] - eg)
            a_b = abs(e1_bytes[b + 2] - eb)
            if a_r > pixel_threshold or a_g > pixel_threshold or a_b > pixel_threshold:
                is_anim = True
                animated_pixels += 1
                anim_mask[i] = 1

        if mx > pixel_threshold:
            mismatched_pixels += 1
            if is_anim:
                animated_mismatched_pixels += 1
            else:
                static_deltas.append((dr, dg, db))
                sum_dr += dr
                sum_dg += dg
                sum_db += db

    n_static = len(static_deltas)
    if n_static > 0:
        mean_dr = sum_dr / float(n_static)
        mean_dg = sum_dg / float(n_static)
        mean_db = sum_db / float(n_static)
        mad_acc = 0.0
        for dr, dg, db in static_deltas:
            mad_acc += (abs(dr - mean_dr) + abs(dg - mean_dg) + abs(db - mean_db)) / 3.0
        uniform_tint_mad = mad_acc / float(n_static)
        uniform_tint_shift = (abs(mean_dr) + abs(mean_dg) + abs(mean_db)) / 3.0
        uniform_tint_mean_rgb = [mean_dr, mean_dg, mean_db]
    else:
        uniform_tint_mad = 0.0
        uniform_tint_shift = 0.0
        uniform_tint_mean_rgb = [0.0, 0.0, 0.0]

    # Per-8x8-cell structural analysis (palette-independent shape, black boxes, scramble)
    cells_x = w // CELL_SIZE
    cells_y = h // CELL_SIZE
    cell_mm_grid = [[0] * cells_x for _ in range(cells_y)]
    mismatched_cells = 0
    nontrivial_mismatched_cells = 0
    shape_matched_cells = 0
    emu_black_box_cells = 0
    emu_scramble_cells = 0

    for cy in range(cells_y):
        y0 = cy * CELL_SIZE
        for cx in range(cells_x):
            x0 = cx * CELL_SIZE
            mm_cnt = 0
            eblk_cnt = 0
            rnblk_cnt = 0
            r_q: list[tuple[int, int, int]] = []
            e_q: list[tuple[int, int, int]] = []
            for py in range(y0, y0 + CELL_SIZE):
                row_off = py * w
                for px in range(x0, x0 + CELL_SIZE):
                    idx = row_off + px
                    b = idx * 3
                    rr, rg, rb = r_bytes[b], r_bytes[b + 1], r_bytes[b + 2]
                    er, eg, eb = e_bytes[b], e_bytes[b + 1], e_bytes[b + 2]
                    if diff_max[idx] > pixel_threshold:
                        mm_cnt += 1
                    if er <= 8 and eg <= 8 and eb <= 8:
                        eblk_cnt += 1
                    if rr > 24 or rg > 24 or rb > 24:
                        rnblk_cnt += 1
                    r_q.append((rr >> 3, rg >> 3, rb >> 3))
                    e_q.append((er >> 3, eg >> 3, eb >> 3))
            cell_mm_grid[cy][cx] = mm_cnt
            if mm_cnt < 4:
                continue
            mismatched_cells += 1
            if eblk_cnt >= 58 and rnblk_cnt >= 38:
                emu_black_box_cells += 1
            sig_r = vsig.canon(r_q)
            if vsig.nontrivial(sig_r):
                nontrivial_mismatched_cells += 1
                sig_e = vsig.canon(e_q)
                if sig_r == sig_e or _is_consistent_recolor(r_q, e_q) >= 0.90:
                    shape_matched_cells += 1
            e_colors = len(set(e_q))
            r_colors = len(set(r_q))
            if e_colors >= 10 and r_colors <= 8:
                e_edge = _cell_edge_rate(e_q)
                r_edge = _cell_edge_rate(r_q)
                if e_edge >= 0.78 and e_edge >= r_edge + 0.22:
                    emu_scramble_cells += 1

    # Locate worst 64x64 (8x8 cells) mismatch cluster
    win_cells = min(8, cells_x, cells_y)
    if win_cells > 0:
        best_cx, best_cy = 0, 0
        best_sum = -1
        for cy in range(cells_y - win_cells + 1):
            for cx in range(cells_x - win_cells + 1):
                s = 0
                for dy in range(win_cells):
                    row = cell_mm_grid[cy + dy]
                    for dx in range(win_cells):
                        s += row[cx + dx]
                if s > best_sum:
                    best_sum = s
                    best_cx, best_cy = cx, cy
        worst_box = [
            best_cx * CELL_SIZE,
            best_cy * CELL_SIZE,
            (best_cx + win_cells) * CELL_SIZE,
            (best_cy + win_cells) * CELL_SIZE,
        ]
        worst_box_mm = max(0, best_sum)
    else:
        worst_box = [0, 0, w, h]
        worst_box_mm = mismatched_pixels

    mismatch_pct = (100.0 * mismatched_pixels / float(total_pixels)) if total_pixels else 0.0
    non_anim_mm = mismatched_pixels - animated_mismatched_pixels
    non_anim_pct = (100.0 * non_anim_mm / float(total_pixels)) if total_pixels else 0.0
    anim_share = (
        animated_mismatched_pixels / float(mismatched_pixels)
        if mismatched_pixels > 0 else 0.0
    )
    shape_ratio = (
        shape_matched_cells / float(nontrivial_mismatched_cells)
        if nontrivial_mismatched_cells > 0 else 0.0
    )

    return FrameComparison(
        width=w,
        height=h,
        pixel_threshold=pixel_threshold,
        total_pixels=total_pixels,
        mismatched_pixels=mismatched_pixels,
        mismatch_pct=mismatch_pct,
        mean_abs_diff=(sum_abs_diff / float(total_pixels * 3)) if total_pixels else 0.0,
        animated_pixels=animated_pixels,
        animated_mismatched_pixels=animated_mismatched_pixels,
        animated_share=anim_share,
        non_animated_mismatch_pct=non_anim_pct,
        emu_black_ratio=(emu_black_pixels / float(total_pixels)) if total_pixels else 0.0,
        render_nonblack_ratio=(render_nonblack_pixels / float(total_pixels)) if total_pixels else 0.0,
        mismatched_cells=mismatched_cells,
        nontrivial_mismatched_cells=nontrivial_mismatched_cells,
        shape_matched_cells=shape_matched_cells,
        shape_match_ratio=shape_ratio,
        emu_black_box_cells=emu_black_box_cells,
        emu_scramble_cells=emu_scramble_cells,
        uniform_tint_mean_rgb=uniform_tint_mean_rgb,
        uniform_tint_shift=uniform_tint_shift,
        uniform_tint_mad=uniform_tint_mad,
        worst_box=worst_box,
        worst_box_mismatched_pixels=worst_box_mm,
        diff_max_bytes=diff_max,
        anim_mask_bytes=anim_mask,
    )


def render_heat_png(
    render_crop: Image.Image,
    emu_crop: Image.Image,
    cmp_result: FrameComparison,
) -> Image.Image:
    """Render a pixel diff heatmap (yellow/orange/red static, cyan animated, white cluster box)."""
    r_bytes = render_crop.convert("RGB").tobytes()
    e_bytes = emu_crop.convert("RGB").tobytes()
    diff_max = cmp_result.diff_max_bytes
    anim_mask = cmp_result.anim_mask_bytes
    thresh = cmp_result.pixel_threshold
    total = cmp_result.total_pixels

    out = bytearray(total * 3)
    for i in range(total):
        b = i * 3
        d = diff_max[i]
        if d <= thresh:
            out[b] = (r_bytes[b] + e_bytes[b]) >> 2
            out[b + 1] = (r_bytes[b + 1] + e_bytes[b + 1]) >> 2
            out[b + 2] = (r_bytes[b + 2] + e_bytes[b + 2]) >> 2
        elif anim_mask[i]:
            out[b], out[b + 1], out[b + 2] = 40, 225, 255
        elif d <= 32:
            out[b], out[b + 1], out[b + 2] = 245, 220, 40
        elif d <= 96:
            out[b], out[b + 1], out[b + 2] = 255, 130, 20
        else:
            out[b], out[b + 1], out[b + 2] = 255, 32, 48

    heat = Image.frombytes("RGB", (cmp_result.width, cmp_result.height), bytes(out))
    if cmp_result.mismatched_pixels > 0 and len(cmp_result.worst_box) == 4:
        x0, y0, x1, y1 = cmp_result.worst_box
        draw = ImageDraw.Draw(heat)
        draw.rectangle((x0, y0, max(x0, x1 - 1), max(y0, y1 - 1)), outline=(255, 255, 255))
    return heat


# ---------------------------------------------------------------------------
# Mismatch Classification
# ---------------------------------------------------------------------------

def classify_mismatch(
    cmp_result: FrameComparison,
    runtime_meta: dict[str, Any] | None = None,
    *,
    match_threshold_pct: float = DEFAULT_MATCH_THRESHOLD_PCT,
) -> dict[str, Any]:
    """Classify parity result into match / expected / needs_review / editor_render_wrong / rom_graphics_wrong."""
    meta = runtime_meta or {}
    ppu = meta.get("ppu") if isinstance(meta.get("ppu"), dict) else {}

    forced_blank = bool(ppu.get("forced_blank", meta.get("forced_blank", False)))
    brightness = int(ppu.get("brightness", meta.get("brightness", 15)))
    cgadsub = int(ppu.get("cgadsub", meta.get("cgadsub", 0)))
    cgwsel = int(ppu.get("cgwsel", meta.get("cgwsel", 0)))
    ts_reg = int(ppu.get("ts", meta.get("ts", 0)))
    fixed_rgb = ppu.get("fixed_rgb", meta.get("fixed_rgb", [0, 0, 0]))
    overlay = int(meta.get("overlay", 0))
    dark_lamp = int(meta.get("dark_lamp", 0))
    hdma_active = bool(meta.get("hdma_active", False))
    bg_vram_ratio = meta.get("bg_vram_nonzero_ratio")
    cgram_bg_rows = meta.get("cgram_bg_nonzero_rows")

    cgadsub_active = (cgadsub & 0x3F) != 0 and (cgwsel & 0x30) != 0x30
    subscreen_bg_active = (ts_reg & 0x03) != 0
    dimmed_brightness = 0 < brightness < 15
    fixed_nonzero = isinstance(fixed_rgb, (list, tuple)) and any(int(c) > 0 for c in fixed_rgb)
    color_math_active = cgadsub_active and (subscreen_bg_active or fixed_nonzero)
    overlay_active = overlay != 0
    dark_lamp_active = dark_lamp != 0
    overlay_or_lamp_active = overlay_active or dark_lamp_active
    ppu_lighting_active = (
        color_math_active
        or dimmed_brightness
        or hdma_active
    )
    lighting_flags_active = ppu_lighting_active or overlay_or_lamp_active
    shape_or_tint_consistent = (
        cmp_result.shape_match_ratio >= 0.50
        or cmp_result.uniform_tint_mad <= 14.0
    )

    signals: dict[str, Any] = {
        "forced_blank": forced_blank,
        "brightness": brightness,
        "cgadsub": f"0x{cgadsub:02X}",
        "cgwsel": f"0x{cgwsel:02X}",
        "ts": f"0x{ts_reg:02X}",
        "fixed_nonzero": fixed_nonzero,
        "color_math_active": color_math_active,
        "overlay": f"0x{overlay:02X}",
        "overlay_active": overlay_active,
        "dark_lamp": dark_lamp,
        "dark_lamp_active": dark_lamp_active,
        "overlay_or_lamp_flagged": overlay_or_lamp_active,
        "hdma_active": hdma_active,
        "ppu_lighting_active": ppu_lighting_active,
        "lighting_flags_active": lighting_flags_active,
        "shape_or_tint_consistent": shape_or_tint_consistent,
        "animated_share": round(cmp_result.animated_share, 4),
        "shape_match_ratio": round(cmp_result.shape_match_ratio, 4),
        "emu_black_box_cells": cmp_result.emu_black_box_cells,
        "emu_scramble_cells": cmp_result.emu_scramble_cells,
        "uniform_tint_shift": round(cmp_result.uniform_tint_shift, 2),
        "uniform_tint_mad": round(cmp_result.uniform_tint_mad, 2),
    }

    # 1. Hard emulator rendering failure: forced blank or black screen
    if (
        forced_blank
        or brightness == 0
        or (cmp_result.emu_black_ratio >= 0.98 and cmp_result.render_nonblack_ratio >= 0.10)
    ):
        reasons = []
        if forced_blank:
            reasons.append("PPU forced_blank=True")
        if brightness == 0:
            reasons.append("PPU brightness=0")
        if cmp_result.emu_black_ratio >= 0.98:
            reasons.append(
                f"emulator frame is {cmp_result.emu_black_ratio * 100:.1f}% black "
                f"vs {cmp_result.render_nonblack_ratio * 100:.1f}% lit render"
            )
        return {
            "classification": "rom_graphics_wrong",
            "subreason": "forced_blank_or_black_screen",
            "reasons": reasons,
            "signals": signals,
        }

    # 2. Within match threshold
    if cmp_result.mismatch_pct <= match_threshold_pct:
        return {
            "classification": "match",
            "subreason": "within_threshold",
            "reasons": [
                f"mismatch {cmp_result.mismatch_pct:.2f}% <= {match_threshold_pct:.2f}%"
            ],
            "signals": signals,
        }

    # 3. Expected: live tile/palette animation detected across T0 vs T1
    if cmp_result.animated_share >= 0.65 or cmp_result.non_animated_mismatch_pct <= match_threshold_pct:
        return {
            "classification": "expected",
            "subreason": "animation",
            "reasons": [
                f"{cmp_result.animated_share * 100:.1f}% of mismatched pixels animated "
                f"across frames (static remainder {cmp_result.non_animated_mismatch_pct:.2f}%)"
            ],
            "signals": signals,
        }

    # 4. ROM-side blank VRAM / CGRAM or scrambled/black-box emulator tiles
    if bg_vram_ratio is not None and float(bg_vram_ratio) < 0.02:
        return {
            "classification": "rom_graphics_wrong",
            "subreason": "vram_blank",
            "reasons": [f"BG VRAM non-zero ratio is {float(bg_vram_ratio):.4f} (< 0.02)"],
            "signals": signals,
        }
    if cgram_bg_rows is not None and int(cgram_bg_rows) < 2:
        return {
            "classification": "rom_graphics_wrong",
            "subreason": "cgram_blank",
            "reasons": [f"Only {int(cgram_bg_rows)} non-zero BG CGRAM row(s)"],
            "signals": signals,
        }
    mm_cells = max(1, cmp_result.mismatched_cells)
    if (
        cmp_result.emu_scramble_cells >= 4
        and (cmp_result.emu_scramble_cells / float(mm_cells)) >= 0.35
    ):
        return {
            "classification": "rom_graphics_wrong",
            "subreason": "scrambled_tiles",
            "reasons": [
                f"{cmp_result.emu_scramble_cells}/{cmp_result.mismatched_cells} mismatched "
                "8x8 cells show high-entropy scrambled VRAM pixel patterns in emulator"
            ],
            "signals": signals,
        }
    if (
        not dark_lamp
        and not dimmed_brightness
        and cmp_result.emu_black_box_cells >= 4
        and (cmp_result.emu_black_box_cells / float(mm_cells)) >= 0.35
    ):
        return {
            "classification": "rom_graphics_wrong",
            "subreason": "emu_black_boxes",
            "reasons": [
                f"{cmp_result.emu_black_box_cells}/{cmp_result.mismatched_cells} mismatched "
                "8x8 cells are solid black boxes in lit emulator frame where render draws art"
            ],
            "signals": signals,
        }

    # 5a. Overlay or dark-lamp areas: flag as needs_review (never auto-passed as expected)
    if overlay_or_lamp_active:
        flag_tags = []
        if overlay_active:
            flag_tags.append(f"overlay=0x{overlay:02X}")
        if dark_lamp_active:
            flag_tags.append(f"dark_lamp={dark_lamp}")
        if color_math_active:
            flag_tags.append(f"CGADSUB=0x{cgadsub:02X}")
            if subscreen_bg_active:
                flag_tags.append(f"TS=0x{ts_reg:02X}")
            if fixed_nonzero:
                flag_tags.append(f"fixed_rgb={list(fixed_rgb)}")
        if dimmed_brightness:
            flag_tags.append(f"brightness={brightness}")
        if hdma_active:
            flag_tags.append("hdma_active=True")
        if overlay_active and dark_lamp_active:
            subreason = "overlay_and_dark_lamp"
        elif overlay_active:
            subreason = "overlay_active"
        else:
            subreason = "dark_lamp_active"
        return {
            "classification": "needs_review",
            "subreason": subreason,
            "reasons": [
                f"Overlay/dark-lamp flag active ({', '.join(flag_tags)}); "
                f"requires review rather than expected "
                f"(shape_match={cmp_result.shape_match_ratio * 100:.1f}%, "
                f"tint_mad={cmp_result.uniform_tint_mad:.1f}, "
                f"shape_or_tint_consistent={shape_or_tint_consistent})"
            ],
            "signals": signals,
        }

    # 5b. Expected: PPU color math, dimmed brightness, or HDMA lighting (must match shape or uniform tint)
    if ppu_lighting_active and shape_or_tint_consistent:
        active_tags = []
        if color_math_active:
            active_tags.append(f"CGADSUB=0x{cgadsub:02X}")
            if subscreen_bg_active:
                active_tags.append(f"TS=0x{ts_reg:02X}")
            if fixed_nonzero:
                active_tags.append(f"fixed_rgb={list(fixed_rgb)}")
        if dimmed_brightness:
            active_tags.append(f"brightness={brightness}")
        if hdma_active:
            active_tags.append("hdma_active=True")
        return {
            "classification": "expected",
            "subreason": "hdma_lighting",
            "reasons": [
                f"PPU/lighting state active ({', '.join(active_tags)}) with "
                f"shape_match={cmp_result.shape_match_ratio * 100:.1f}%, "
                f"tint_mad={cmp_result.uniform_tint_mad:.1f}"
            ],
            "signals": signals,
        }
    # 5c. Offline global uniform tint / brightness ramp (broad screen coverage)
    if (
        cmp_result.mismatch_pct >= 25.0
        and cmp_result.uniform_tint_shift >= 12.0
        and cmp_result.uniform_tint_mad <= 10.0
        and cmp_result.shape_match_ratio >= 0.70
        and cmp_result.emu_black_box_cells == 0
    ):
        return {
            "classification": "expected",
            "subreason": "lighting_or_tint_shift",
            "reasons": [
                f"Uniform full-frame tint shift {cmp_result.uniform_tint_mean_rgb} "
                f"(MAD={cmp_result.uniform_tint_mad:.1f}, "
                f"shape_match={cmp_result.shape_match_ratio * 100:.1f}%)"
            ],
            "signals": signals,
        }

    # 6. Editor render discrepancy (coherent lit static emulator frame disagrees with z3ed)
    if cmp_result.nontrivial_mismatched_cells > 0 and cmp_result.shape_match_ratio >= 0.55:
        return {
            "classification": "editor_render_wrong",
            "subreason": "palette_mismatch",
            "reasons": [
                f"Tile shapes match on {cmp_result.shape_matched_cells}/"
                f"{cmp_result.nontrivial_mismatched_cells} nontrivial mismatched cells "
                f"({cmp_result.shape_match_ratio * 100:.1f}%) while RGB palette disagrees"
            ],
            "signals": signals,
        }
    return {
        "classification": "editor_render_wrong",
        "subreason": "tile_or_sheet_override",
        "reasons": [
            f"Coherent static emulator BG differs structurally from oracle-render "
            f"({cmp_result.mismatch_pct:.2f}% mismatch, "
            f"shape_match={cmp_result.shape_match_ratio * 100:.1f}%)"
        ],
        "signals": signals,
    }


# ---------------------------------------------------------------------------
# ALTTP ROM-Font 4-Panel >=2x Sheets (>=768px per panel)
# ---------------------------------------------------------------------------

def _draw_scaled_box(
    img: Image.Image,
    box: list[int],
    scale: int,
    color: tuple[int, int, int] = (255, 64, 64),
) -> None:
    if len(box) != 4:
        return
    x0, y0, x1, y1 = [v * scale for v in box]
    draw = ImageDraw.Draw(img)
    for inset in range(2):
        draw.rectangle(
            (x0 + inset, y0 + inset, max(x0 + inset, x1 - 1 - inset), max(y0 + inset, y1 - 1 - inset)),
            outline=color,
        )


def build_target_four_panel_sheet(
    render_crop: Image.Image,
    emu_crop: Image.Image,
    heat_img: Image.Image,
    record: dict[str, Any],
    out_path: Path,
    *,
    min_scale: int = 3,
) -> Path:
    """Build a 4-panel >=2x (>=768px/panel) ALTTP ROM-font sheet for one target."""
    w, h = render_crop.size
    scale = max(2, min_scale)
    while w * scale < 768:
        scale += 1
    pw, ph = w * scale, h * scale
    gutter = 12
    cap_h = 26
    banner_scale = 2
    banner_pad = 8

    kind = str(record.get("kind", "room"))
    tid = str(record.get("id", "0x000"))
    tid_disp = "$" + tid[2:] if tid.lower().startswith("0x") else tid
    mm_pct = float(record.get("mismatch_pct", 0.0))
    cls_name = str(record.get("classification", "unknown"))
    subreason = str(record.get("subreason", ""))
    banner_lines = [
        f"{kind.upper()} {tid_disp} - MISMATCH {mm_pct:.2f} PCT",
        f"CLASS: {cls_name.upper()} - {subreason.upper()}",
    ]
    if record.get("diagnostic_only"):
        banner_lines.append("DIAGNOSTIC ONLY - NOT QUALIFICATION")
    banner_h = banner_pad * 2 + (8 * banner_scale) * len(banner_lines) + (len(banner_lines) - 1) * 4

    sheet_w = gutter + pw + gutter + pw + gutter
    sheet_h = banner_h + gutter + (cap_h + ph) + gutter + (cap_h + ph) + gutter
    sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 20, 28))
    rom_font_draw.draw_caption_bar(sheet, banner_lines, scale=banner_scale, pad=banner_pad, bg=(16, 16, 40))

    metrics = record.get("metrics") or {}
    worst_box = metrics.get("worst_box") or [0, 0, min(64, w), min(64, h)]
    has_mm = int(metrics.get("mismatched_pixels", 0)) > 0

    p1 = render_crop.convert("RGB").resize((pw, ph), _NEAREST)
    p2 = emu_crop.convert("RGB").resize((pw, ph), _NEAREST)
    p3 = heat_img.convert("RGB").resize((pw, ph), _NEAREST)
    if has_mm:
        _draw_scaled_box(p1, worst_box, scale, color=(255, 220, 40))
        _draw_scaled_box(p2, worst_box, scale, color=(255, 220, 40))

    # Panel 4: Zoomed worst-region side-by-side + heat zoom + ROM-font metrics
    p4 = Image.new("RGB", (pw, ph), (22, 24, 34))
    bx0, by0, bx1, by1 = [int(v) for v in worst_box]
    bx0 = max(0, min(w - 1, bx0))
    by0 = max(0, min(h - 1, by0))
    bx1 = max(bx0 + 1, min(w, bx1))
    by1 = max(by0 + 1, min(h, by1))
    cw_box = bx1 - bx0
    ch_box = by1 - by0
    zoom = max(2, min((pw - 72) // (2 * cw_box), (ph // 2 - 40) // ch_box))
    zw, zh = cw_box * zoom, ch_box * zoom
    r_sub = render_crop.convert("RGB").crop((bx0, by0, bx1, by1)).resize((zw, zh), _NEAREST)
    e_sub = emu_crop.convert("RGB").crop((bx0, by0, bx1, by1)).resize((zw, zh), _NEAREST)
    h_zoom = max(2, min(zoom, (pw // 2 - 48) // cw_box, (ph - zh - 68) // ch_box))
    hw_z, hh_z = cw_box * h_zoom, ch_box * h_zoom
    h_sub = heat_img.convert("RGB").crop((bx0, by0, bx1, by1)).resize((hw_z, hh_z), _NEAREST)

    left_x = 24
    right_x = left_x + zw + 24
    rom_font_draw.draw_text(p4, "RENDER", xy=(left_x, 8), scale=2, fill=(255, 220, 90))
    rom_font_draw.draw_text(p4, "EMULATOR BG", xy=(right_x, 8), scale=2, fill=(255, 220, 90))
    p4.paste(r_sub, (left_x, 32))
    p4.paste(e_sub, (right_x, 32))

    row2_y = 32 + zh + 20
    p4.paste(h_sub, (left_x, row2_y))
    align = record.get("alignment") or {}
    stat_x = left_x + hw_z + 24
    stat_lines = [
        f"MISMATCH: {mm_pct:.2f} PCT",
        f"STATIC: {float(metrics.get('non_animated_mismatch_pct', mm_pct)):.2f} PCT",
        f"ANIM: {float(metrics.get('animated_share', 0.0)) * 100:.1f} PCT",
        f"SHAPE: {float(metrics.get('shape_match_ratio', 0.0)) * 100:.1f} PCT",
        f"BLACKBOX: {int(metrics.get('emu_black_box_cells', 0))}",
        f"SCRAMBLE: {int(metrics.get('emu_scramble_cells', 0))}",
        f"SHIFT: {int(align.get('dx', 0))} {int(align.get('dy', 0))}",
        f"ENTRY: {str(record.get('entry_mode', UNVERIFIED_OFFLINE_ENTRY_MODE))[:20]}",
    ]
    sy = row2_y
    for line in stat_lines:
        if sy + 18 <= ph:
            rom_font_draw.draw_text(p4, line, xy=(stat_x, sy), scale=2, fill=(230, 235, 245))
        sy += 24

    panels = [
        (gutter, banner_h + gutter, "1: ORACLE-RENDER", p1),
        (gutter + pw + gutter, banner_h + gutter, "2: EMULATOR BG", p2),
        (gutter, banner_h + gutter + cap_h + ph + gutter, "3: DIFF HEATMAP", p3),
        (gutter + pw + gutter, banner_h + gutter + cap_h + ph + gutter, "4: WORST REGION ZOOM", p4),
    ]
    draw = ImageDraw.Draw(sheet)
    for px, py, label, panel_img in panels:
        draw.rectangle((px, py, px + pw - 1, py + cap_h - 1), fill=(32, 36, 54))
        rom_font_draw.draw_text(sheet, label, xy=(px + 6, py + 5), scale=2, fill=(255, 224, 110))
        sheet.paste(panel_img, (px, py + cap_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    return out_path


def build_worst_summary_sheet(
    worst_items: list[tuple[dict[str, Any], Image.Image, Image.Image, Image.Image]],
    summary: dict[str, Any],
    out_path: Path,
    *,
    scale: int = 2,
) -> Path:
    """Build ONE 4-panel >=2x (>=768px/panel) ALTTP ROM-font sheet for top <=3 mismatches."""
    top = worst_items[:3]
    sc = max(2, scale)
    cell_w = SNES_FRAME_W * sc
    cell_h = SNES_FRAME_H * sc
    inner_gap = 8
    panel_w = max(768, cell_w * 3 + inner_gap * 2)
    cap_h = 26
    gutter = 12
    summary_h = 220
    banner_scale = 2
    banner_pad = 8

    banner_lines = [
        f"ORACLE RENDER PARITY - TOP {len(top)} WORST MISMATCHES",
        f"TOTAL: {summary.get('total_targets', 0)}  PASS: {summary.get('match_count', 0)}  "
        f"EXP: {summary.get('expected_count', 0)}  REV: {summary.get('needs_review_count', 0)}  "
        f"ED: {summary.get('editor_render_wrong_count', 0)}  "
        f"ROM: {summary.get('rom_graphics_wrong_count', 0)}",
    ]
    if summary.get("diagnostic_count", 0) > 0:
        banner_lines.append("DIAGNOSTIC INJECTED - EXCLUDED FROM BASELINES")
    banner_h = banner_pad * 2 + (8 * banner_scale) * len(banner_lines) + (len(banner_lines) - 1) * 4

    # Up to 3 mismatch panels + 1 summary/legend panel = at most 4 panels total
    n_mm_panels = len(top)
    sheet_w = gutter + panel_w + gutter
    sheet_h = (
        banner_h
        + gutter
        + n_mm_panels * (cap_h + cell_h + gutter)
        + (cap_h + summary_h + gutter)
    )
    sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 20, 28))
    rom_font_draw.draw_caption_bar(sheet, banner_lines, scale=banner_scale, pad=banner_pad, bg=(16, 16, 40))
    draw = ImageDraw.Draw(sheet)

    y = banner_h + gutter
    for idx, (rec, r_img, e_img, h_img) in enumerate(top, start=1):
        kind = str(rec.get("kind", "room")).upper()
        tid = str(rec.get("id", "0x000"))
        tid_disp = "$" + tid[2:] if tid.lower().startswith("0x") else tid
        mm = float(rec.get("mismatch_pct", 0.0))
        cls_name = str(rec.get("classification", "unknown")).upper()
        sub = str(rec.get("subreason", "")).upper()
        header = f"{idx}: {kind} {tid_disp} - {mm:.2f} PCT - {cls_name} - {sub}"
        draw.rectangle((gutter, y, gutter + panel_w - 1, y + cap_h - 1), fill=(32, 36, 54))
        rom_font_draw.draw_text(sheet, header[:88], xy=(gutter + 6, y + 5), scale=2, fill=(255, 224, 110))

        py = y + cap_h
        r_s = r_img.convert("RGB").resize((cell_w, cell_h), _NEAREST)
        e_s = e_img.convert("RGB").resize((cell_w, cell_h), _NEAREST)
        h_s = h_img.convert("RGB").resize((cell_w, cell_h), _NEAREST)
        sheet.paste(r_s, (gutter, py))
        sheet.paste(e_s, (gutter + cell_w + inner_gap, py))
        sheet.paste(h_s, (gutter + (cell_w + inner_gap) * 2, py))
        y = py + cell_h + gutter

    # Final panel (panel #len(top)+1, always <= 4): Legend + Classification Ledger
    draw.rectangle((gutter, y, gutter + panel_w - 1, y + cap_h - 1), fill=(32, 36, 54))
    rom_font_draw.draw_text(
        sheet,
        f"{n_mm_panels + 1}: CLASSIFICATION SUMMARY AND LEGEND",
        xy=(gutter + 6, y + 5),
        scale=2,
        fill=(255, 224, 110),
    )
    py = y + cap_h
    draw.rectangle((gutter, py, gutter + panel_w - 1, py + summary_h - 1), fill=(24, 28, 40))
    legend_lines = [
        "COLUMNS LEFT TO RIGHT: ORACLE-RENDER 2X - EMULATOR BG 2X - HEATMAP 2X",
        "HEAT KEY: YELLOW LOW - ORANGE MED - RED HIGH - CYAN ANIMATED",
        f"MATCH: {summary.get('match_count', 0)}  EXPECTED: {summary.get('expected_count', 0)}  "
        f"REVIEW: {summary.get('needs_review_count', 0)}  "
        f"EDITOR: {summary.get('editor_render_wrong_count', 0)}  "
        f"ROM: {summary.get('rom_graphics_wrong_count', 0)}",
        f"ERRORS: {summary.get('error_count', 0)}  "
        f"DIAGNOSTIC: {summary.get('diagnostic_count', 0)}  "
        f"RATCHET: {str(summary.get('ratchet_status', 'NONE')).upper()}",
    ]
    ly = py + 16
    for line in legend_lines:
        rom_font_draw.draw_text(sheet, line, xy=(gutter + 16, ly), scale=2, fill=(230, 236, 248))
        ly += 40

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    return out_path


# ---------------------------------------------------------------------------
# Baseline Ratchet (Fail-Closed)
# ---------------------------------------------------------------------------

def validate_baseline_doc(doc: Any, *, base_dir: Path | None = None) -> dict[str, Any]:
    """Validate an oracle.render_parity_baseline.v1 JSON document."""
    if not isinstance(doc, dict):
        raise ValueError("Baseline document must be a JSON object")
    if doc.get("schema") != SCHEMA_BASELINE:
        raise ValueError(
            f"Unsupported baseline schema: {doc.get('schema')!r} (expected {SCHEMA_BASELINE!r})"
        )
    raw_doc_sha = doc.get("rom_sha256")
    doc_rom_sha: str | None = None
    if raw_doc_sha is not None:
        doc_rom_sha = _normalize_sha256(raw_doc_sha)
        if doc_rom_sha is None:
            raise ValueError(
                f"Invalid top-level rom_sha256 in baseline: {raw_doc_sha!r} "
                "(expected non-zero 64-char hex SHA-256)"
            )
    entries = doc.get("entries")
    if not isinstance(entries, dict):
        raise ValueError("Baseline 'entries' must be a JSON object")
    if entries:
        raw_doc_proof = doc.get("emulator_proof")
        if not isinstance(raw_doc_proof, str) or raw_doc_proof != QUALIFYING_ENTRY_MODE:
            raise ValueError(
                f"Non-empty baseline requires top-level emulator_proof={QUALIFYING_ENTRY_MODE!r}, "
                f"got {raw_doc_proof!r}"
            )
        if _is_truthy_flag(doc.get("stub")):
            raise ValueError(
                f"Non-empty baseline cannot have a truthy stub flag (stub={doc.get('stub')!r})"
            )
    for key, row in entries.items():
        if not isinstance(key, str) or not isinstance(row, dict):
            raise ValueError(f"Invalid baseline entry for {key!r}")
        mm = row.get("mismatch_pct")
        if not isinstance(mm, (int, float)) or isinstance(mm, bool) or mm < 0:
            raise ValueError(f"Invalid mismatch_pct in baseline entry {key!r}: {mm!r}")
        cls_name = row.get("classification")
        if cls_name not in VALID_CLASSIFICATIONS:
            raise ValueError(
                f"Invalid classification in baseline entry {key!r}: {cls_name!r}"
            )
        if "max_allowed_pct" in row:
            cap = row["max_allowed_pct"]
            if not isinstance(cap, (int, float)) or isinstance(cap, bool) or cap < 0:
                raise ValueError(
                    f"Invalid max_allowed_pct in baseline entry {key!r}: {cap!r}"
                )
        raw_mode = row.get("entry_mode")
        if not isinstance(raw_mode, str) or raw_mode not in QUALIFYING_ENTRY_MODES:
            raise ValueError(
                f"Non-qualifying entry_mode forbidden in baseline for {key!r}: "
                f"entry_mode={raw_mode!r} (allowed: {sorted(QUALIFYING_ENTRY_MODES)})"
            )
        raw_mech = row.get("capture_mechanism")
        if raw_mech is not None and (not isinstance(raw_mech, str) or raw_mech not in QUALIFYING_ENTRY_MODES):
            raise ValueError(
                f"Non-qualifying capture_mechanism forbidden in baseline for {key!r}: "
                f"capture_mechanism={raw_mech!r}"
            )
        raw_row_proof = row.get("emulator_proof")
        if raw_row_proof is not None and (not isinstance(raw_row_proof, str) or raw_row_proof != QUALIFYING_ENTRY_MODE):
            raise ValueError(
                f"Non-qualifying emulator_proof forbidden in baseline for {key!r}: "
                f"emulator_proof={raw_row_proof!r}"
            )
        injected = row.get("injected_writes")
        if (
            _is_truthy_flag(row.get("diagnostic_only"))
            or row.get("baseline_eligible") is False
            or row.get("sprites_hidden") is False
            or _has_injected_writes(injected)
        ):
            raise ValueError(
                f"Non-qualifying diagnostic entry forbidden in baseline for {key!r} "
                f"(entry_mode={raw_mode!r}, diagnostic_only={row.get('diagnostic_only')!r})"
            )
        raw_row_sha = row.get("rom_sha256")
        row_sha = _normalize_sha256(raw_row_sha)
        if row_sha is None:
            raise ValueError(
                f"Baseline entry {key!r} missing valid non-zero 64-char hex rom_sha256: {raw_row_sha!r}"
            )
        if doc_rom_sha is not None and row_sha != doc_rom_sha:
            raise ValueError(
                f"Baseline entry {key!r} rom_sha256 {row_sha!r} does not match "
                f"document rom_sha256 {doc_rom_sha!r}"
            )
        raw_tape, tape_conflict = _extract_input_tape(row)
        if tape_conflict:
            raise ValueError(
                f"Baseline entry {key!r} failed input_tape verification: {tape_conflict}"
            )
        norm_tape, _actual_tape_sha, tape_err = _verify_input_tape_evidence(
            raw_tape,
            row.get("tape_sha256"),
            base_dir=base_dir,
        )
        if tape_err or norm_tape is None:
            raise ValueError(
                f"Baseline entry {key!r} failed input_tape verification: {tape_err}"
            )
    return doc


def load_baseline(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Baseline file not found: {path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in baseline {path}: {exc}") from exc
    return validate_baseline_doc(doc, base_dir=path.parent)


def build_baseline_document(
    report: dict[str, Any],
    *,
    tolerance_pct: float = DEFAULT_TOLERANCE_PCT,
    allow_partial: bool = False,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Build a baseline JSON document from allow-listed cold_boot_earned results only."""
    raw_report_sha = report.get("rom_sha256")
    report_sha = _normalize_sha256(raw_report_sha) if raw_report_sha is not None else None
    if raw_report_sha is not None and report_sha is None:
        raise ValueError(
            f"Refusing to write baseline: invalid top-level rom_sha256={raw_report_sha!r} "
            "(expected non-zero 64-char hex SHA-256)"
        )
    entries: dict[str, Any] = {}
    entry_shas: set[str] = set()
    errors: list[str] = []
    excluded_diagnostic: list[str] = []
    for rec in report.get("results", []):
        key = rec["key"]
        if rec.get("error"):
            errors.append(f"{key}: {rec['error']}")
            continue
        non_qual, nq_reason = _is_non_qualifying_record(
            rec, report_rom_sha256=raw_report_sha, base_dir=base_dir
        )
        if non_qual:
            excluded_diagnostic.append(f"{key} ({nq_reason})")
            continue
        rec_sha = _normalize_sha256(rec.get("rom_sha256")) or report_sha
        raw_rec_tape, tape_conflict = _extract_input_tape(rec)
        assert not tape_conflict
        rec_tape, rec_tape_sha, tape_err = _verify_input_tape_evidence(
            raw_rec_tape,
            rec.get("tape_sha256"),
            base_dir=base_dir,
        )
        assert (
            rec_sha is not None
            and rec_tape is not None
            and rec_tape_sha is not None
            and not tape_err
        )
        entry_shas.add(rec_sha)
        mm = round(float(rec["mismatch_pct"]), 4)
        max_allowed = round(min(100.0, mm + tolerance_pct), 4)
        entry: dict[str, Any] = {
            "kind": rec["kind"],
            "id": rec["id"],
            "mismatch_pct": mm,
            "max_allowed_pct": max_allowed,
            "classification": rec["classification"],
            "subreason": rec.get("subreason", ""),
            "entry_mode": QUALIFYING_ENTRY_MODE,
            "rom_sha256": rec_sha,
            "input_tape": rec_tape,
            "tape_sha256": rec_tape_sha,
        }
        if rec.get("entrance_id") is not None:
            entry["entrance_id"] = rec["entrance_id"]
        if rec.get("via_room") is not None:
            entry["via_room"] = rec["via_room"]
        if rec.get("overworld_phase") is not None:
            entry["overworld_phase"] = int(rec["overworld_phase"])
            entry["overworld_phase_applies_to"] = str(
                rec.get("overworld_phase_applies_to") or OVERWORLD_PHASE_APPLIES_TO
            )
        align = rec.get("alignment") or {}
        if "dx" in align and "dy" in align:
            entry["align_dx"] = int(align["dx"])
            entry["align_dy"] = int(align["dy"])
        entries[key] = entry

    if excluded_diagnostic and not entries:
        raise ValueError(
            f"Refusing to write baseline: all {len(excluded_diagnostic)} target(s) failed "
            f"the baseline allow-list (only {QUALIFYING_ENTRY_MODE!r} with non-zero 64-hex "
            f"rom_sha256 and existing input_tape qualifies per AGENTS.md): "
            f"{'; '.join(excluded_diagnostic[:5])}"
        )
    if excluded_diagnostic and not allow_partial:
        raise ValueError(
            f"Refusing to write baseline with {len(excluded_diagnostic)} non-qualifying "
            "target(s) excluded by the baseline allow-list per AGENTS.md "
            "(pass --allow-partial-baseline to write only qualifying targets): "
            f"{'; '.join(excluded_diagnostic[:5])}"
        )
    if errors and not allow_partial:
        raise ValueError(
            f"Refusing to write baseline with {len(errors)} errored target(s) "
            f"(pass --allow-partial-baseline to override): {'; '.join(errors[:5])}"
        )
    if len(entry_shas) > 1:
        raise ValueError(
            "Refusing to write baseline: qualifying entries span multiple ROM SHA-256 values: "
            f"{sorted(entry_shas)}"
        )

    doc_rom_sha = (
        report_sha
        if report_sha is not None
        else (next(iter(entry_shas)) if len(entry_shas) == 1 else None)
    )
    raw_proof = report.get("emulator_proof")
    if entries:
        if _is_truthy_flag(report.get("stub")):
            raise ValueError(
                f"Refusing to write non-empty baseline with truthy stub flag (stub={report.get('stub')!r})"
            )
        if not isinstance(raw_proof, str) or raw_proof != QUALIFYING_ENTRY_MODE:
            raise ValueError(
                f"Refusing to write non-empty baseline: emulator_proof={raw_proof!r} "
                f"(expected {QUALIFYING_ENTRY_MODE!r})"
            )
        doc_proof = QUALIFYING_ENTRY_MODE
    else:
        doc_proof = UNVERIFIED_OFFLINE_ENTRY_MODE

    doc: dict[str, Any] = {
        "schema": SCHEMA_BASELINE,
        "emulator_proof": doc_proof,
        "rom_sha256": doc_rom_sha,
        "render_rom_sha256": report.get("render_rom_sha256"),
        "z3ed_version": report.get("z3ed_version"),
        "pixel_threshold": report.get("pixel_threshold", DEFAULT_PIXEL_THRESHOLD),
        "match_threshold_pct": report.get("match_threshold_pct", DEFAULT_MATCH_THRESHOLD_PCT),
        "default_tolerance_pct": tolerance_pct,
        "default_rooms": [format_target_id("room", r) for r in DEFAULT_ROOMS],
        "default_maps": [format_target_id("map", m) for m in DEFAULT_MAPS],
        "entries": entries,
    }
    if excluded_diagnostic:
        doc["excluded_diagnostic_targets"] = excluded_diagnostic
    return validate_baseline_doc(doc, base_dir=base_dir)


def evaluate_ratchet(
    results: list[dict[str, Any]],
    baseline: dict[str, Any],
    *,
    tolerance_pct: float | None = None,
    strict: bool = False,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Evaluate current results against a baseline ratchet."""
    validate_baseline_doc(baseline, base_dir=base_dir)
    entries = baseline["entries"]
    tol = (
        float(tolerance_pct)
        if tolerance_pct is not None
        else float(baseline.get("default_tolerance_pct", DEFAULT_TOLERANCE_PCT))
    )

    baselined_pass: list[dict[str, Any]] = []
    improved: list[dict[str, Any]] = []
    new_pass: list[dict[str, Any]] = []
    regressions: list[dict[str, Any]] = []
    new_failures: list[dict[str, Any]] = []
    strict_failures: list[dict[str, Any]] = []

    for rec in results:
        key = rec["key"]
        err = rec.get("error")
        base = entries.get(key)
        if base is not None:
            if err:
                regressions.append({
                    "key": key,
                    "reason": f"target errored: {err}",
                    "baseline_pct": base["mismatch_pct"],
                    "baseline_class": base["classification"],
                })
                continue
            cur_mm = float(rec["mismatch_pct"])
            cur_cls = rec["classification"]
            base_mm = float(base["mismatch_pct"])
            base_cls = base["classification"]
            max_allowed = float(base.get("max_allowed_pct", base_mm + tol))
            cur_sev = CLASSIFICATION_SEVERITY[cur_cls]
            base_sev = CLASSIFICATION_SEVERITY[base_cls]

            if cur_mm > max_allowed:
                regressions.append({
                    "key": key,
                    "reason": f"mismatch_pct {cur_mm:.2f}% > max_allowed {max_allowed:.2f}% (baseline {base_mm:.2f}%)",
                    "current_pct": cur_mm,
                    "baseline_pct": base_mm,
                    "max_allowed_pct": max_allowed,
                    "current_class": cur_cls,
                    "baseline_class": base_cls,
                })
            elif cur_sev > base_sev:
                regressions.append({
                    "key": key,
                    "reason": f"classification regressed {base_cls} -> {cur_cls}",
                    "current_pct": cur_mm,
                    "baseline_pct": base_mm,
                    "current_class": cur_cls,
                    "baseline_class": base_cls,
                })
            else:
                if cur_mm + tol < base_mm or cur_sev < base_sev:
                    improved.append({
                        "key": key,
                        "current_pct": cur_mm,
                        "baseline_pct": base_mm,
                        "current_class": cur_cls,
                        "baseline_class": base_cls,
                    })
                baselined_pass.append({"key": key, "current_pct": cur_mm, "current_class": cur_cls})
                if strict and cur_cls in FAILING_CLASSIFICATIONS:
                    strict_failures.append({
                        "key": key,
                        "reason": f"strict mode rejects baselined {cur_cls} ({cur_mm:.2f}%)",
                        "current_pct": cur_mm,
                        "current_class": cur_cls,
                    })
        else:
            if err:
                new_failures.append({"key": key, "reason": f"unbaselined error: {err}"})
                continue
            cur_mm = float(rec["mismatch_pct"])
            cur_cls = rec["classification"]
            if cur_cls in FAILING_CLASSIFICATIONS:
                new_failures.append({
                    "key": key,
                    "reason": f"unbaselined {cur_cls} ({cur_mm:.2f}%)",
                    "current_pct": cur_mm,
                    "current_class": cur_cls,
                })
            else:
                new_pass.append({"key": key, "current_pct": cur_mm, "current_class": cur_cls})

    ok = (
        len(regressions) == 0
        and len(new_failures) == 0
        and (not strict or len(strict_failures) == 0)
    )
    return {
        "ok": ok,
        "status": "pass" if ok else "fail",
        "strict": strict,
        "tolerance_pct": tol,
        "baselined_pass_count": len(baselined_pass),
        "improved_count": len(improved),
        "new_pass_count": len(new_pass),
        "regression_count": len(regressions),
        "new_failure_count": len(new_failures),
        "strict_failure_count": len(strict_failures),
        "improved": improved,
        "regressions": regressions,
        "new_failures": new_failures,
        "strict_failures": strict_failures,
    }


# ---------------------------------------------------------------------------
# Reference Rendering (`oracle-render`) & Live Emulator BG Capture (Diagnostic)
# ---------------------------------------------------------------------------

def invoke_oracle_render(
    *,
    kind: str,
    target_id: int,
    render_rom: Path,
    out_png: Path,
    project_context: Path | None = None,
    compiled_build_receipt: Path | None = None,
    graphics_entrance: int | None = None,
    overworld_phase: int | None = None,
    z3ed: Path | None = None,
) -> list[str]:
    """Render a dungeon room or overworld screen via Scripts/Tools/oracle_render.py."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    oracle_render_script = REPO_ROOT / "Scripts/Tools/oracle_render.py"
    cmd = [sys.executable, str(oracle_render_script)]
    if kind == "room":
        cmd.extend([
            "dungeon-render",
            f"--rom={render_rom}",
            f"--room=0x{target_id:03X}",
            f"--output={out_png}",
        ])
        if z3ed is not None:
            cmd.append(f"--z3ed={z3ed}")
        if project_context is not None:
            cmd.append(f"--project-context={project_context}")
        if compiled_build_receipt is not None:
            cmd.append(f"--compiled-build-receipt={compiled_build_receipt}")
        if graphics_entrance is not None:
            cmd.append(f"--graphics-entrance=0x{graphics_entrance:02X}")
    else:
        cmd.extend([
            "overworld-render",
            f"--rom={render_rom}",
            f"--screen=0x{target_id:02X}",
            f"--out={out_png}",
        ])
        if overworld_phase is not None:
            if overworld_phase not in (0, 1, 2):
                raise ValueError(
                    f"Invalid overworld_phase={overworld_phase!r}; expected 0, 1, or 2"
                )
            cmd.append(f"--phase={overworld_phase}")
        if z3ed is not None:
            cmd.append(f"--z3ed={z3ed}")
        if project_context is not None:
            cmd.append(f"--project-context={project_context}")

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not out_png.is_file():
        stderr_tail = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(
            f"oracle-render {kind} {format_target_id(kind, target_id)} failed "
            f"(rc={proc.returncode}): {stderr_tail}"
        )
    return cmd


def _capture_bg_only_pair(
    rt: Any,
    *,
    anim_gap_frames: int = DEFAULT_ANIM_GAP_FRAMES,
) -> dict[str, Any]:
    """Mask OBJ ($10) and BG3 HUD ($04) out of TM/TS, capture T0 & T1 BG frames + PPU."""
    orig_tm = int(rt.u8(WRAM_TMQ))
    orig_ts = int(rt.u8(WRAM_TSQ))
    masked_tm = orig_tm & ~TM_HIDE_SPRITES_AND_HUD_MASK
    masked_ts = orig_ts & ~TM_HIDE_SPRITES_AND_HUD_MASK
    try:
        for _ in range(4):
            rt.w8(WRAM_TMQ, masked_tm)
            rt.w8(WRAM_TSQ, masked_ts)
            rt.step(1)
        probe0 = rt.probe()
        rgba0 = rt.screenshot_rgba()
        cam_x = int(rt.u16(WRAM_BG2H))
        cam_y = int(rt.u16(WRAM_BG2V))
        bg1_x = int(rt.u16(WRAM_BG1H))
        bg1_y = int(rt.u16(WRAM_BG1V))
        dark_lamp = int(rt.u8(WRAM_DARKLAMP))
        overlay = int(rt.u8(WRAM_OVERLAY))
        game_state = int(rt.u8(SRAM_GAME_STATE))
        ow_phase = game_state_to_phase(game_state)

        ppu = probe0.get("ppu") if isinstance(probe0.get("ppu"), dict) else {}
        bg_vram_ratio: float | None = None
        if hasattr(rt, "read_vram_words"):
            bg_adr = int((ppu.get("bg_tile_adr") or [0])[0])
            vram_words = rt.read_vram_words(bg_adr, 2048)
            if vram_words:
                bg_vram_ratio = sum(1 for w in vram_words if w != 0) / float(len(vram_words))
        cgram_bg_rows: int | None = None
        if hasattr(rt, "read_cgram_words"):
            cgram = rt.read_cgram_words()
            if len(cgram) >= 128:
                cgram_bg_rows = sum(
                    1 for row in range(8)
                    if any(w != 0 for w in cgram[row * 16 + 1:row * 16 + 16])
                )

        for _ in range(max(1, anim_gap_frames)):
            rt.w8(WRAM_TMQ, masked_tm)
            rt.w8(WRAM_TSQ, masked_ts)
            rt.step(1)
        rgba1 = rt.screenshot_rgba()
    finally:
        rt.w8(WRAM_TMQ, orig_tm)
        rt.w8(WRAM_TSQ, orig_ts)

    img_t0 = Image.frombytes("RGBA", (SNES_FRAME_W, SNES_FRAME_H), rgba0).convert("RGB")
    img_t1 = Image.frombytes("RGBA", (SNES_FRAME_W, SNES_FRAME_H), rgba1).convert("RGB")
    return {
        "emu_t0": img_t0,
        "emu_t1": img_t1,
        "cam_x": cam_x,
        "cam_y": cam_y,
        "bg1_x": bg1_x,
        "bg1_y": bg1_y,
        "game_state": game_state,
        "overworld_phase": ow_phase,
        "overworld_phase_applies_to": OVERWORLD_PHASE_APPLIES_TO,
        "runtime_meta": {
            "module": probe0.get("module"),
            "sub": probe0.get("sub"),
            "area": probe0.get("area"),
            "room": probe0.get("room"),
            "game_state": game_state,
            "overworld_phase": ow_phase,
            "overworld_phase_applies_to": OVERWORLD_PHASE_APPLIES_TO,
            "overlay": overlay,
            "dark_lamp": dark_lamp,
            "sprites_hidden": True,
            "hud_hidden": True,
            "orig_tm": f"0x{orig_tm:02X}",
            "masked_tm": f"0x{masked_tm:02X}",
            "orig_ts": f"0x{orig_ts:02X}",
            "masked_ts": f"0x{masked_ts:02X}",
            "bg_vram_nonzero_ratio": bg_vram_ratio,
            "cgram_bg_nonzero_rows": cgram_bg_rows,
            "ppu": ppu,
        },
    }


def capture_room_via_native_frame(
    rom_path: Path,
    room_id: int,
    qx: int,
    qy: int,
    entrance_id: int,
    out_png: Path,
) -> dict[str, Any]:
    """Diagnostic-only warp fallback delegating to native_frame.capture (sprites visible)."""
    info = native_frame.capture(rom_path, room_id, qx, qy, entrance_id, out_png)
    bx = (room_id & 0x0F) << 9
    by = (room_id & 0xF0) << 5
    return {
        "emu_t0": Image.open(out_png).convert("RGB"),
        "emu_t1": None,
        "cam_x": bx + (qx << 8),
        "cam_y": by + (qy << 8),
        "runtime_meta": {
            "module": info.get("module"),
            "sub": info.get("sub"),
            "room": room_id,
            "sprites_hidden": False,
            "hud_hidden": True,
            "native_frame_fallback": True,
        },
    }


def _capture_live_target(
    rt: Any,
    sc: Any,
    rom_path: Path,
    rom_bytes: bytes,
    *,
    kind: str,
    target_id: int,
    entrance_overrides: dict[int, int],
    exit_overrides: dict[int, int],
    anim_gap_frames: int,
    time_hour: int,
    phase_override: int | None,
    allow_room_warp: bool,
    warp_quadrant: tuple[int, int],
    warp_fallback_entrance: int,
    scratch_dir: Path,
) -> dict[str, Any]:
    """Diagnostic-injected LakeSnes capture (SRAM/WRAM pokes + direct module load; never baseline-eligible)."""
    time_addr = getattr(sc, "WRAM_TIME_HOURS", None)
    game_state_addr = getattr(sc, "SRAM_GAME_STATE", SRAM_GAME_STATE)

    if kind == "room":
        ent, ent_src = resolve_room_entrance(rom_bytes, target_id, overrides=entrance_overrides)
        if ent is None:
            if allow_room_warp:
                raw_png = scratch_dir / f"native_warp_room_{target_id:03X}.png"
                cap = capture_room_via_native_frame(
                    rom_path, target_id, warp_quadrant[0], warp_quadrant[1],
                    warp_fallback_entrance, raw_png,
                )
                cap["entry_mode"] = DIAGNOSTIC_ENTRY_MODE
                cap["diagnostic_only"] = True
                cap["target_lookup_source"] = ent_src
                cap["capture_mechanism"] = "native_frame_warp_fallback"
                cap["injected_writes"] = [
                    {
                        "note": (
                            "native_frame.capture injects DEFAULT_POST_INTRO_KALYXO, "
                            "calls enter_entrance, and forces warp-pad fade ($7E0011=0x15) "
                            "with OBJ sprites visible (sprites_hidden=False)"
                        )
                    }
                ]
                cap["entrance_id"] = format_target_id("map", warp_fallback_entrance)
                cap["graphics_entrance"] = warp_fallback_entrance
                return cap
            raise RuntimeError(
                f"No direct dungeon entrance maps to room 0x{target_id:03X} "
                "(supply --entrance-map or --allow-room-warp)"
            )
        rt.boot_to_playable()
        writes = [dict(w) for w in sc.DEFAULT_POST_INTRO_KALYXO]
        if time_addr is not None:
            writes.append({"addr": time_addr, "value": time_hour})
        rt.apply_writes(writes)
        rt.enter_entrance(ent, expected_room=target_id)
        landed_mod = int(rt.u8(WRAM_MODULE))
        landed_room = int(rt.u16(WRAM_ROOM))
        if landed_mod != 0x07 or landed_room != target_id:
            raise RuntimeError(
                f"Entrance 0x{ent:02X} landed in module=0x{landed_mod:02X} "
                f"room=0x{landed_room:03X} (expected room 0x{target_id:03X})"
            )
        cap = _capture_bg_only_pair(rt, anim_gap_frames=anim_gap_frames)
        recorded_writes = _format_injected_writes(writes)
        recorded_writes.append({
            "addr": f"0x{WRAM_MODULE:06X}",
            "value": "0x05",
            "reason": f"debug_entrance_load(entrance=0x{ent:02X}, expected_room=0x{target_id:03X})",
        })
        cap["entry_mode"] = DIAGNOSTIC_ENTRY_MODE
        cap["diagnostic_only"] = True
        cap["target_lookup_source"] = ent_src
        cap["capture_mechanism"] = "debug_entrance_load"
        cap["injected_writes"] = recorded_writes
        cap["entrance_id"] = f"0x{ent:02X}"
        cap["graphics_entrance"] = ent
        return cap

    via_room, expected_area, exit_src = resolve_map_exit(
        rom_bytes, target_id, overrides=exit_overrides
    )
    if via_room is None:
        raise RuntimeError(
            f"No overworld exit table entry targets map 0x{target_id:02X} "
            "(supply --exit-map)"
        )
    rt.boot_to_playable()
    writes = [dict(w) for w in sc.DEFAULT_POST_INTRO_KALYXO]
    if phase_override is not None:
        replaced = False
        for w in writes:
            if int(w.get("addr", -1)) == game_state_addr:
                w["value"] = phase_override
                replaced = True
        if not replaced:
            writes.append({"addr": game_state_addr, "value": phase_override})
    if 0x40 <= expected_area < 0x80:
        writes.extend([
            {"addr": getattr(sc, "SRAM_SAVED_WORLD", 0x7EF3CA), "value": 0x40},
            {"addr": getattr(sc, "WRAM_WORLDFLAG", 0x7E0FFF), "value": 0x01},
            {"addr": getattr(sc, "SRAM_PEARL", 0x7EF357), "value": 0x01},
        ])
    if time_addr is not None:
        writes.append({"addr": time_addr, "value": time_hour})
    rt.apply_writes(writes)
    rt.load_overworld(via_room, expected_area=expected_area)
    landed_mod = int(rt.u8(WRAM_MODULE))
    landed_area = int(rt.u8(WRAM_AREA))
    if landed_mod not in (0x09, 0x0B) or landed_area != expected_area:
        raise RuntimeError(
            f"Overworld exit via_room=0x{via_room:04X} landed in module=0x{landed_mod:02X} "
            f"area=0x{landed_area:02X} (expected area 0x{expected_area:02X})"
        )
    cap = _capture_bg_only_pair(rt, anim_gap_frames=anim_gap_frames)
    parent_id, size_code = resolve_overworld_parent_and_size(rom_bytes, target_id)
    recorded_writes = _format_injected_writes(writes)
    recorded_writes.append({
        "addr": f"0x{WRAM_MODULE:06X}",
        "value": "0x08",
        "reason": f"debug_overworld_load(via_room=0x{via_room:04X}, expected_area=0x{expected_area:02X})",
    })
    cap["entry_mode"] = DIAGNOSTIC_ENTRY_MODE
    cap["diagnostic_only"] = True
    cap["target_lookup_source"] = exit_src
    cap["capture_mechanism"] = "debug_overworld_load"
    cap["injected_writes"] = recorded_writes
    cap["via_room"] = f"0x{via_room:04X}"
    cap["parent_id"] = parent_id
    cap["size_code"] = size_code
    cap["landed_area"] = f"0x{landed_area:02X}"
    cap["time_hour"] = time_hour
    return cap


# ---------------------------------------------------------------------------
# End-to-End Evaluation (Offline Pairs or Live ROM)
# ---------------------------------------------------------------------------

def evaluate_pair(
    *,
    kind: str,
    target_id: int,
    render_img: Image.Image,
    emu_img: Image.Image,
    emu_t1_img: Image.Image | None = None,
    cam_x: int | None = None,
    cam_y: int | None = None,
    parent_id: int | None = None,
    runtime_meta: dict[str, Any] | None = None,
    entry_mode: str = UNVERIFIED_OFFLINE_ENTRY_MODE,
    diagnostic_only: Any = None,
    rom_sha256: str | None = None,
    input_tape: str | None = None,
    tape_path: str | None = None,
    tape_sha256: str | None = None,
    target_lookup_source: str | None = None,
    capture_mechanism: str | None = None,
    emulator_proof: str | None = None,
    injected_writes: Any = None,
    entrance_id: str | None = None,
    via_room: str | None = None,
    overworld_phase: int | None = None,
    time_hour: int | None = None,
    pixel_threshold: int = DEFAULT_PIXEL_THRESHOLD,
    match_threshold_pct: float = DEFAULT_MATCH_THRESHOLD_PCT,
    align_window: int = DEFAULT_ALIGN_WINDOW,
    crop_top: int = 0,
    out_dir: Path | None = None,
    base_dir: Path | None = None,
) -> tuple[dict[str, Any], Image.Image, Image.Image, Image.Image]:
    """Align, compare, classify, and optionally write per-target PNG artifacts."""
    key = format_target_key(kind, target_id)
    tid_str = format_target_id(kind, target_id)
    fortress_flag = (
        (kind == "room" and target_id in FORTRESS_ROOMS)
        or (kind == "map" and target_id in FORTRESS_OW_MAPS)
    )

    if cam_x is not None and cam_y is not None:
        origin_info = compute_expected_crop_origin(
            kind, target_id, cam_x, cam_y, render_img.size, emu_img.size, parent_id=parent_id
        )
        expected_origin = (origin_info["x"], origin_info["y"])
    else:
        origin_info = {"x": 0, "y": 0, "raw_x": 0, "raw_y": 0, "clamped": False}
        expected_origin = (0, 0)

    aligned_render, aligned_emu, align_info = align_render_to_emu(
        render_img, emu_img, expected_origin, align_window=align_window, crop_top=crop_top
    )
    align_info["origin_clamped"] = origin_info["clamped"]

    aligned_t1: Image.Image | None = None
    if emu_t1_img is not None:
        t1_rgb = emu_t1_img.convert("RGB")
        aligned_t1 = (
            t1_rgb.crop((0, crop_top, t1_rgb.size[0], t1_rgb.size[1]))
            if crop_top > 0 else t1_rgb
        )

    cmp_res = compare_aligned_frames(
        aligned_render, aligned_emu, emu_t1_crop=aligned_t1, pixel_threshold=pixel_threshold
    )
    cls_res = classify_mismatch(
        cmp_res, runtime_meta, match_threshold_pct=match_threshold_pct
    )
    heat_img = render_heat_png(aligned_render, aligned_emu, cmp_res)

    artifacts: dict[str, str] = {}
    if out_dir is not None:
        slug = f"{kind}_{tid_str[2:]}"
        tdir = out_dir / "targets" / slug
        tdir.mkdir(parents=True, exist_ok=True)
        r_p = tdir / "render_aligned.png"
        e_p = tdir / "emu_bg.png"
        h_p = tdir / "heat.png"
        aligned_render.save(r_p, format="PNG")
        aligned_emu.save(e_p, format="PNG")
        heat_img.save(h_p, format="PNG")
        artifacts = {
            "render_aligned_png": str(r_p),
            "emu_bg_png": str(e_p),
            "heat_png": str(h_p),
        }

    sprites_hidden: bool | None = None
    if isinstance(runtime_meta, dict) and "sprites_hidden" in runtime_meta:
        sprites_hidden = bool(runtime_meta["sprites_hidden"])
    is_diagnostic = (
        _is_truthy_flag(diagnostic_only)
        or _has_injected_writes(injected_writes)
        or entry_mode == DIAGNOSTIC_ENTRY_MODE
        or sprites_hidden is False
        or (isinstance(runtime_meta, dict) and bool(runtime_meta.get("native_frame_fallback")))
    )
    norm_sha = _normalize_sha256(rom_sha256)
    stored_sha = norm_sha if norm_sha is not None else rom_sha256
    raw_tape, tape_conflict = _extract_input_tape(
        {"input_tape": input_tape, "tape_path": tape_path}
    )
    norm_tape = _normalize_input_tape(raw_tape) if not tape_conflict else _normalize_input_tape(input_tape)
    norm_tape_sha = _normalize_sha256(tape_sha256)
    stored_tape_sha = norm_tape_sha if norm_tape_sha is not None else tape_sha256
    phase_applies_to = OVERWORLD_PHASE_APPLIES_TO if overworld_phase is not None else None

    record: dict[str, Any] = {
        "key": key,
        "kind": kind,
        "id": tid_str,
        "fortress_space": fortress_flag,
        "entry_mode": entry_mode,
        "diagnostic_only": is_diagnostic,
        "sprites_hidden": sprites_hidden,
        "rom_sha256": stored_sha,
        "input_tape": norm_tape,
        "target_lookup_source": target_lookup_source,
        "capture_mechanism": capture_mechanism,
        "injected_writes": _normalize_injected_writes(injected_writes),
        "entrance_id": entrance_id,
        "via_room": via_room,
        "overworld_phase": overworld_phase,
        "overworld_phase_applies_to": phase_applies_to,
        "time_hour": time_hour,
        "mismatch_pct": round(cmp_res.mismatch_pct, 4),
        "classification": cls_res["classification"],
        "subreason": cls_res["subreason"],
        "reasons": cls_res["reasons"],
        "signals": cls_res["signals"],
        "alignment": align_info,
        "metrics": cmp_res.to_metrics_dict(),
        "artifacts": artifacts,
    }
    if tape_conflict:
        record["input_tape"] = input_tape
        record["tape_path"] = tape_path
    if tape_sha256 is not None:
        record["tape_sha256"] = stored_tape_sha
    if emulator_proof is not None:
        record["emulator_proof"] = emulator_proof
    non_qual, nq_reason = _is_non_qualifying_record(record, base_dir=base_dir)
    record["baseline_eligible"] = not non_qual
    if non_qual:
        record["baseline_ineligible_reason"] = nq_reason
    return record, aligned_render, aligned_emu, heat_img


def summarize_results(results: list[dict[str, Any]], ratchet: dict[str, Any] | None = None) -> dict[str, Any]:
    counts = {c: 0 for c in VALID_CLASSIFICATIONS}
    errors = 0
    diagnostic_count = 0
    baseline_eligible_count = 0
    for rec in results:
        if _is_truthy_flag(rec.get("diagnostic_only")) or rec.get("entry_mode") == DIAGNOSTIC_ENTRY_MODE:
            diagnostic_count += 1
        if rec.get("baseline_eligible") is True:
            baseline_eligible_count += 1
        if rec.get("error"):
            errors += 1
        else:
            cls_name = rec.get("classification")
            if cls_name in counts:
                counts[cls_name] += 1
    return {
        "total_targets": len(results),
        "match_count": counts["match"],
        "expected_count": counts["expected"],
        "needs_review_count": counts["needs_review"],
        "editor_render_wrong_count": counts["editor_render_wrong"],
        "rom_graphics_wrong_count": counts["rom_graphics_wrong"],
        "diagnostic_count": diagnostic_count,
        "baseline_eligible_count": baseline_eligible_count,
        "error_count": errors,
        "ratchet_status": ratchet["status"] if ratchet is not None else "none",
    }


def format_markdown_report(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "# Render vs Emulator BG Parity Report",
        "",
        f"- Schema: `{report['schema']}`",
        f"- Emulator proof: `{report.get('emulator_proof', 'unknown')}`",
        f"- ROM SHA-256: `{report.get('rom_sha256')}`",
        f"- Targets: {s['total_targets']} (match={s['match_count']}, expected={s['expected_count']}, "
        f"needs_review={s['needs_review_count']}, "
        f"editor_render_wrong={s['editor_render_wrong_count']}, "
        f"rom_graphics_wrong={s['rom_graphics_wrong_count']}, "
        f"diagnostic={s['diagnostic_count']}, errors={s['error_count']})",
        f"- Ratchet: `{s['ratchet_status']}`",
    ]
    if report.get("diagnostic_only") or s["diagnostic_count"] > 0:
        lines.append(
            "- **Warning:** Diagnostic injected capture(s) present — NOT graphical qualification "
            "and strictly excluded from `--write-baseline`."
        )
    if any(r.get("overworld_phase") is not None for r in report.get("results", [])):
        lines.append(
            f"- **Note:** Overworld `phase` is provenance only "
            f"(`overworld_phase_applies_to={OVERWORLD_PHASE_APPLIES_TO}`; z3ed filters "
            "sprite markers only, not tiles or palettes)."
        )
    lines.extend([
        "",
        "| Target | Mismatch % | Classification | Subreason | Entry | Phase | Shift |",
        "|---|---:|---|---|---|---|---|",
    ])
    for rec in report.get("results", []):
        if rec.get("error"):
            lines.append(f"| `{rec['key']}` | ERROR | error | {rec['error']} | - | - | - |")
            continue
        al = rec.get("alignment") or {}
        shift = f"({al.get('dx', 0)},{al.get('dy', 0)})"
        ph = rec.get("overworld_phase")
        ph_disp = str(ph) if ph is not None else "-"
        lines.append(
            f"| `{rec['key']}` | {rec['mismatch_pct']:.2f}% | `{rec['classification']}` | "
            f"`{rec.get('subreason', '')}` | `{rec.get('entry_mode', '')}` | `{ph_disp}` | `{shift}` |"
        )
    if report.get("sheets"):
        lines.append("")
        lines.append("## Generated Sheets")
        for sh in report["sheets"]:
            lines.append(f"- `{sh}`")
    return "\n".join(lines) + "\n"


def _resolve_relative(base_dir: Path, raw_path: str | None) -> Path | None:
    if not raw_path:
        return None
    p = Path(raw_path)
    return p if p.is_absolute() else (base_dir / p)


def _run_offline_pairs(
    pairs_json: Path,
    *,
    pixel_threshold: int,
    match_threshold_pct: float,
    align_window: int,
    crop_top: int,
    out_dir: Path | None,
) -> tuple[dict[str, Any], list[tuple[dict[str, Any], Image.Image, Image.Image, Image.Image]]]:
    doc = json.loads(pairs_json.read_text(encoding="utf-8"))
    if isinstance(doc, list):
        pairs = doc
        meta_doc: dict[str, Any] = {}
    elif isinstance(doc, dict) and isinstance(doc.get("pairs"), list):
        pairs = doc["pairs"]
        meta_doc = doc
    else:
        raise ValueError(f"Expected list or object with 'pairs' list in {pairs_json}")

    base_dir = pairs_json.parent
    results: list[dict[str, Any]] = []
    visuals: list[tuple[dict[str, Any], Image.Image, Image.Image, Image.Image]] = []
    for row in pairs:
        kind = str(row.get("kind", "room"))
        if kind not in ("room", "map"):
            raise ValueError(f"Invalid target kind in {pairs_json}: {kind!r}")
        tid = parse_hex_int(str(row["id"]))
        key = format_target_key(kind, tid)
        try:
            r_path = _resolve_relative(base_dir, row.get("render_png"))
            e_path = _resolve_relative(base_dir, row.get("emu_png"))
            e1_path = _resolve_relative(base_dir, row.get("emu_t1_png"))
            if r_path is None or not r_path.is_file():
                raise FileNotFoundError(f"Missing render_png: {r_path}")
            if e_path is None or not e_path.is_file():
                raise FileNotFoundError(f"Missing emu_png: {e_path}")
            r_img = Image.open(r_path).convert("RGB")
            e_img = Image.open(e_path).convert("RGB")
            e1_img = Image.open(e1_path).convert("RGB") if e1_path and e1_path.is_file() else None
            raw_phase = row.get("overworld_phase", row.get("phase"))
            ow_phase = int(raw_phase) if raw_phase is not None else None
            raw_entry_mode = row.get("entry_mode")
            if raw_entry_mode is None or (isinstance(raw_entry_mode, str) and not raw_entry_mode.strip()):
                entry_mode = UNVERIFIED_OFFLINE_ENTRY_MODE
            else:
                entry_mode = str(raw_entry_mode).strip()
            row_rom_sha = row["rom_sha256"] if "rom_sha256" in row else meta_doc.get("rom_sha256")
            if "input_tape" in row or "tape_path" in row:
                row_input_tape = row.get("input_tape")
                row_tape_path = row.get("tape_path")
            else:
                row_input_tape = meta_doc.get("input_tape")
                row_tape_path = meta_doc.get("tape_path")
            row_tape_sha = row["tape_sha256"] if "tape_sha256" in row else meta_doc.get("tape_sha256")
            rec, ar, ae, ht = evaluate_pair(
                kind=kind,
                target_id=tid,
                render_img=r_img,
                emu_img=e_img,
                emu_t1_img=e1_img,
                cam_x=row.get("cam_x"),
                cam_y=row.get("cam_y"),
                parent_id=parse_hex_int(str(row["parent_id"])) if row.get("parent_id") is not None else None,
                runtime_meta=row.get("runtime_meta"),
                entry_mode=entry_mode,
                diagnostic_only=row.get("diagnostic_only"),
                rom_sha256=row_rom_sha,
                input_tape=row_input_tape,
                tape_path=row_tape_path,
                tape_sha256=row_tape_sha,
                target_lookup_source=row.get("target_lookup_source"),
                capture_mechanism=row.get("capture_mechanism"),
                emulator_proof=row.get("emulator_proof"),
                injected_writes=row.get("injected_writes"),
                entrance_id=row.get("entrance_id"),
                via_room=row.get("via_room"),
                overworld_phase=ow_phase,
                time_hour=row.get("time_hour"),
                pixel_threshold=pixel_threshold,
                match_threshold_pct=match_threshold_pct,
                align_window=align_window,
                crop_top=crop_top,
                out_dir=out_dir,
                base_dir=base_dir,
            )
            results.append(rec)
            visuals.append((rec, ar, ae, ht))
        except Exception as exc:
            results.append({
                "key": key,
                "kind": kind,
                "id": format_target_id(kind, tid),
                "error": f"{type(exc).__name__}: {exc}",
            })

    non_error_results = [r for r in results if not r.get("error")]
    default_proof = (
        QUALIFYING_ENTRY_MODE
        if non_error_results and all(r.get("baseline_eligible") is True for r in non_error_results)
        else UNVERIFIED_OFFLINE_ENTRY_MODE
    )
    report = {
        "schema": SCHEMA_REPORT,
        "emulator_proof": meta_doc.get("emulator_proof", default_proof),
        "diagnostic_only": any(_is_truthy_flag(r.get("diagnostic_only")) for r in results),
        "rom_sha256": meta_doc.get("rom_sha256"),
        "render_rom_sha256": meta_doc.get("render_rom_sha256"),
        "z3ed_version": meta_doc.get("z3ed_version"),
        "pixel_threshold": pixel_threshold,
        "match_threshold_pct": match_threshold_pct,
        "results": results,
        "sheets": [],
    }
    return report, visuals


def _run_live_rom(
    *,
    rom_path: Path,
    render_rom: Path,
    project_context: Path | None,
    compiled_build_receipt: Path | None,
    z3ed: Path | None,
    rooms: list[int],
    maps: list[int],
    entrance_overrides: dict[int, int],
    exit_overrides: dict[int, int],
    pixel_threshold: int,
    match_threshold_pct: float,
    align_window: int,
    crop_top: int,
    anim_gap_frames: int,
    time_hour: int,
    phase_override: int | None,
    allow_room_warp: bool,
    warp_quadrant: tuple[int, int],
    warp_fallback_entrance: int,
    out_dir: Path | None,
) -> tuple[dict[str, Any], list[tuple[dict[str, Any], Image.Image, Image.Image, Image.Image]]]:
    import lakesnes_gauntlet as lg
    import scenarios as sc

    rom_bytes = rom_path.read_bytes()
    rom_sha = hashlib.sha256(rom_bytes).hexdigest()
    render_rom_sha = sha256_file(render_rom)

    z3ed_ver: str | None = None
    try:
        import oracle_render as _or
        z3ed_bin = _or.resolve_tool(str(z3ed) if z3ed is not None else None)
        banner = subprocess.check_output([str(z3ed_bin), "--version"], text=True)
        z3ed_ver = banner.splitlines()[0].strip() if banner else None
    except Exception:
        z3ed_ver = None

    targets: list[tuple[str, int]] = [("room", r) for r in rooms] + [("map", m) for m in maps]
    results: list[dict[str, Any]] = []
    visuals: list[tuple[dict[str, Any], Image.Image, Image.Image, Image.Image]] = []

    rt = lg.LakeSnesRuntime(rom_bytes)
    try:
        with tempfile.TemporaryDirectory(prefix="oos_render_parity_") as tmp:
            tmp_dir = Path(tmp)
            for kind, tid in targets:
                key = format_target_key(kind, tid)
                tid_str = format_target_id(kind, tid)
                try:
                    cap = _capture_live_target(
                        rt, sc, rom_path, rom_bytes,
                        kind=kind,
                        target_id=tid,
                        entrance_overrides=entrance_overrides,
                        exit_overrides=exit_overrides,
                        anim_gap_frames=anim_gap_frames,
                        time_hour=time_hour,
                        phase_override=phase_override,
                        allow_room_warp=allow_room_warp,
                        warp_quadrant=warp_quadrant,
                        warp_fallback_entrance=warp_fallback_entrance,
                        scratch_dir=tmp_dir,
                    )
                    ow_phase = cap.get("overworld_phase") if kind == "map" else None
                    raw_render = (
                        (out_dir / "renders" / f"{kind}_{tid_str[2:]}.png")
                        if out_dir is not None
                        else (tmp_dir / f"render_{kind}_{tid_str[2:]}.png")
                    )
                    invoke_oracle_render(
                        kind=kind,
                        target_id=tid,
                        render_rom=render_rom,
                        out_png=raw_render,
                        project_context=project_context,
                        compiled_build_receipt=compiled_build_receipt,
                        graphics_entrance=cap.get("graphics_entrance"),
                        overworld_phase=ow_phase,
                        z3ed=z3ed,
                    )
                    render_img = Image.open(raw_render).convert("RGB")
                    rec, ar, ae, ht = evaluate_pair(
                        kind=kind,
                        target_id=tid,
                        render_img=render_img,
                        emu_img=cap["emu_t0"],
                        emu_t1_img=cap.get("emu_t1"),
                        cam_x=cap["cam_x"],
                        cam_y=cap["cam_y"],
                        parent_id=cap.get("parent_id"),
                        runtime_meta=cap.get("runtime_meta"),
                        entry_mode=str(cap.get("entry_mode", DIAGNOSTIC_ENTRY_MODE)),
                        diagnostic_only=cap.get("diagnostic_only", True),
                        rom_sha256=rom_sha,
                        target_lookup_source=cap.get("target_lookup_source"),
                        capture_mechanism=cap.get("capture_mechanism"),
                        injected_writes=cap.get("injected_writes"),
                        entrance_id=cap.get("entrance_id"),
                        via_room=cap.get("via_room"),
                        overworld_phase=ow_phase,
                        time_hour=cap.get("time_hour"),
                        pixel_threshold=pixel_threshold,
                        match_threshold_pct=match_threshold_pct,
                        align_window=align_window,
                        crop_top=crop_top,
                        out_dir=out_dir,
                    )
                    results.append(rec)
                    visuals.append((rec, ar, ae, ht))
                except Exception as exc:
                    results.append({
                        "key": key,
                        "kind": kind,
                        "id": tid_str,
                        "entry_mode": DIAGNOSTIC_ENTRY_MODE,
                        "diagnostic_only": True,
                        "baseline_eligible": False,
                        "error": f"{type(exc).__name__}: {exc}",
                    })
    finally:
        rt.close()

    report = {
        "schema": SCHEMA_REPORT,
        "emulator_proof": "diagnostic_injected_not_qualification",
        "diagnostic_only": True,
        "phase_override": phase_override,
        "rom": str(rom_path),
        "rom_sha256": rom_sha,
        "render_rom": str(render_rom),
        "render_rom_sha256": render_rom_sha,
        "z3ed_version": z3ed_ver,
        "pixel_threshold": pixel_threshold,
        "match_threshold_pct": match_threshold_pct,
        "results": results,
        "sheets": [],
    }
    return report, visuals


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Compare oracle-render PNGs against emulator BG frames with baseline ratchet.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--rom", type=Path, default=None,
        help="Compiled playable ROM for diagnostic_injected LakeSnes capture (excluded from baselines)",
    )
    ap.add_argument(
        "--render-rom", type=Path, default=None,
        help="Optional authoring ROM for oracle-render (defaults to --rom)",
    )
    ap.add_argument("--project-context", type=Path, default=None, help="Matching project.yaze for oracle-render")
    ap.add_argument("--compiled-build-receipt", type=Path, default=None, help="Verified build receipt for compiled dungeon renders")
    ap.add_argument("--z3ed", type=Path, default=None, help="Explicit z3ed binary override for oracle-render")
    ap.add_argument(
        "--rooms", type=str, default=None,
        help="Comma-separated dungeon room hex IDs, ranges (0x4A-0x4C), or 'default10'",
    )
    ap.add_argument(
        "--maps", type=str, default=None,
        help="Comma-separated overworld map hex IDs, ranges (0x20-0x23), or 'default10'",
    )
    ap.add_argument(
        "--pairs-json", type=Path, default=None,
        help=(
            "Offline pre-captured PNG/meta pairs JSON (runs comparison/ratchet/sheets without emulator; "
            "refused outright by --write-baseline)"
        ),
    )
    ap.add_argument("--entrance-map", type=Path, default=None, help="Optional JSON mapping room_hex -> entrance_hex")
    ap.add_argument("--exit-map", type=Path, default=None, help="Optional JSON mapping map_hex -> via_room_hex")
    ap.add_argument("--out-dir", type=Path, default=None, help="Directory for heat PNGs, 4-panel sheets, and reports")
    ap.add_argument("--baseline", type=Path, default=None, help="Ratchet baseline JSON (fail on regressions/new failures)")
    ap.add_argument(
        "--write-baseline", nargs="?", const="__USE_BASELINE__", default=None,
        help=(
            "Write baseline JSON from allow-listed cold_boot_earned targets carrying "
            "rom_sha256 and input_tape (optional path; defaults to --baseline). "
            "Refuses --pairs-json input outright (exit nonzero, nothing written) until "
            "a native cold-boot capture mode exists in render_parity.py."
        ),
    )
    ap.add_argument(
        "--allow-partial-baseline", action="store_true",
        help="Allow --write-baseline to skip errored or non-qualifying targets when allow-listed targets remain",
    )
    ap.add_argument("--tolerance-pct", type=float, default=DEFAULT_TOLERANCE_PCT, help="Allowed mismatch %% margin above baseline")
    ap.add_argument("--pixel-threshold", type=int, default=DEFAULT_PIXEL_THRESHOLD, help="Per-channel RGB tolerance (default 8)")
    ap.add_argument("--match-threshold-pct", type=float, default=DEFAULT_MATCH_THRESHOLD_PCT, help="Max %% mismatch still classified 'match'")
    ap.add_argument("--align-window", type=int, default=DEFAULT_ALIGN_WINDOW, help="Max +/- px local camera alignment search (default 8)")
    ap.add_argument("--crop-top", type=int, default=0, help="Optional top scanlines to ignore (default 0; BG3 HUD hidden)")
    ap.add_argument("--anim-gap-frames", type=int, default=DEFAULT_ANIM_GAP_FRAMES, help="Frames between T0 and T1 animation probe")
    ap.add_argument("--time-hour", type=int, default=12, help="In-game hour for overworld captures (default 12 noon)")
    ap.add_argument(
        "--phase", type=int, choices=(0, 1, 2), default=None,
        help="Override SRAM_GAME_STATE ($7EF3C5) and z3ed overworld --phase (0, 1, or 2)",
    )
    ap.add_argument("--top-sheets", type=int, default=DEFAULT_TOP_SHEETS, help="Number of worst mismatches to render 4-panel sheets for")
    ap.add_argument(
        "--allow-room-warp", action="store_true",
        help="Allow diagnostic-only native_frame warp fallback (sprites visible; excluded from baselines)",
    )
    ap.add_argument("--quadrant", type=int, nargs=2, default=(0, 0), metavar=("QX", "QY"), help="Quadrant for --allow-room-warp fallback")
    ap.add_argument("--fallback-entrance", type=parse_hex_int, default=0x2A, help="Entrance ID for --allow-room-warp fallback")
    ap.add_argument("--strict", action="store_true", help="Fail on any needs_review, editor_render_wrong, or rom_graphics_wrong even if baselined")
    ap.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    ap.add_argument("--out-json", type=Path, default=None, help="Explicit path to write JSON report")
    ap.add_argument("--out-md", type=Path, default=None, help="Explicit path to write Markdown summary")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    write_baseline_path: Path | None = None
    if args.write_baseline is not None:
        if args.write_baseline == "__USE_BASELINE__":
            if args.baseline is None:
                ap.error("--write-baseline without a path requires --baseline <path>")
            write_baseline_path = args.baseline
        else:
            write_baseline_path = Path(args.write_baseline)

    if args.pairs_json is None and args.rom is None:
        ap.error("Specify either --rom (live diagnostic capture) or --pairs-json (offline comparison)")
    if args.pairs_json is not None and args.rom is not None:
        ap.error("--rom and --pairs-json are mutually exclusive")

    if write_baseline_path is not None and args.pairs_json is not None:
        print(
            "ERROR: --write-baseline refuses --pairs-json input outright until a native "
            "cold-boot capture mode exists in render_parity.py (no baseline file written).",
            file=sys.stderr,
        )
        return 1

    # Fail-closed baseline pre-check before launching heavy work
    baseline_doc: dict[str, Any] | None = None
    if args.baseline is not None and (write_baseline_path is None or write_baseline_path != args.baseline):
        try:
            baseline_doc = load_baseline(args.baseline)
        except (FileNotFoundError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    try:
        entrance_overrides = _load_int_mapping(args.entrance_map)
        exit_overrides = _load_int_mapping(args.exit_map)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.pairs_json is not None:
        if not args.pairs_json.is_file():
            print(f"ERROR: pairs JSON not found: {args.pairs_json}", file=sys.stderr)
            return 2
        try:
            report, visuals = _run_offline_pairs(
                args.pairs_json,
                pixel_threshold=args.pixel_threshold,
                match_threshold_pct=args.match_threshold_pct,
                align_window=args.align_window,
                crop_top=args.crop_top,
                out_dir=args.out_dir,
            )
        except (OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
    else:
        if not args.rom.is_file():
            print(f"ERROR: ROM not found: {args.rom}", file=sys.stderr)
            return 2
        render_rom = args.render_rom if args.render_rom is not None else args.rom
        if not render_rom.is_file():
            print(f"ERROR: render ROM not found: {render_rom}", file=sys.stderr)
            return 2
        try:
            rooms = parse_id_list(args.rooms, kind="room", max_id=0x03FF, default_ids=DEFAULT_ROOMS)
            maps = parse_id_list(args.maps, kind="map", max_id=0xBF, default_ids=DEFAULT_MAPS)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        if not rooms and not maps:
            ap.error("Specify at least one target via --rooms and/or --maps (or 'default10')")
        report, visuals = _run_live_rom(
            rom_path=args.rom,
            render_rom=render_rom,
            project_context=args.project_context,
            compiled_build_receipt=args.compiled_build_receipt,
            z3ed=args.z3ed,
            rooms=rooms,
            maps=maps,
            entrance_overrides=entrance_overrides,
            exit_overrides=exit_overrides,
            pixel_threshold=args.pixel_threshold,
            match_threshold_pct=args.match_threshold_pct,
            align_window=args.align_window,
            crop_top=args.crop_top,
            anim_gap_frames=args.anim_gap_frames,
            time_hour=args.time_hour,
            phase_override=args.phase,
            allow_room_warp=args.allow_room_warp,
            warp_quadrant=(int(args.quadrant[0]), int(args.quadrant[1])),
            warp_fallback_entrance=int(args.fallback_entrance),
            out_dir=args.out_dir,
        )

    # Baseline write or ratchet check
    ratchet: dict[str, Any] | None = None
    if write_baseline_path is not None:
        try:
            new_base = build_baseline_document(
                report,
                tolerance_pct=args.tolerance_pct,
                allow_partial=args.allow_partial_baseline,
                base_dir=write_baseline_path.parent,
            )
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        write_baseline_path.parent.mkdir(parents=True, exist_ok=True)
        write_baseline_path.write_text(json.dumps(new_base, indent=2) + "\n", encoding="utf-8")
        report["written_baseline"] = str(write_baseline_path)
        ratchet = evaluate_ratchet(
            report["results"],
            new_base,
            tolerance_pct=args.tolerance_pct,
            strict=args.strict,
            base_dir=write_baseline_path.parent,
        )
    elif baseline_doc is not None:
        ratchet = evaluate_ratchet(
            report["results"],
            baseline_doc,
            tolerance_pct=args.tolerance_pct,
            strict=args.strict,
            base_dir=args.baseline.parent,
        )

    report["summary"] = summarize_results(report["results"], ratchet=ratchet)
    if ratchet is not None:
        report["ratchet"] = ratchet

    # Build 4-panel >=2x ROM-font sheets for the worst mismatches
    if args.out_dir is not None and visuals and args.top_sheets > 0:
        ranked = sorted(
            visuals,
            key=lambda item: (
                CLASSIFICATION_SEVERITY.get(item[0].get("classification", "match"), 0),
                float(item[0].get("mismatch_pct", 0.0)),
            ),
            reverse=True,
        )
        top_items = ranked[: args.top_sheets]
        sheets_out: list[str] = []
        summary_sheet = build_worst_summary_sheet(
            top_items, report["summary"], args.out_dir / "worst_mismatches_4panel.png", scale=2
        )
        sheets_out.append(str(summary_sheet))
        for rank_idx, (rec, ar, ae, ht) in enumerate(top_items, start=1):
            slug = f"{rec['kind']}_{rec['id'][2:]}"
            p = build_target_four_panel_sheet(
                ar, ae, ht, rec, args.out_dir / "sheets" / f"worst_{rank_idx:02d}_{slug}_4panel.png"
            )
            sheets_out.append(str(p))
        report["sheets"] = sheets_out

    out_json = args.out_json or (args.out_dir / "parity_report.json" if args.out_dir is not None else None)
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    out_md = args.out_md or (args.out_dir / "parity_report.md" if args.out_dir is not None else None)
    if out_md is not None:
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(format_markdown_report(report), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        s = report["summary"]
        print(
            f"render_parity: targets={s['total_targets']} match={s['match_count']} "
            f"expected={s['expected_count']} needs_review={s['needs_review_count']} "
            f"editor_wrong={s['editor_render_wrong_count']} "
            f"rom_wrong={s['rom_graphics_wrong_count']} diagnostic={s['diagnostic_count']} "
            f"errors={s['error_count']} ratchet={s['ratchet_status']}"
        )

    if ratchet is not None:
        return 0 if ratchet["ok"] else 1
    s = report["summary"]
    if (
        s["error_count"] > 0
        or s["needs_review_count"] > 0
        or s["editor_render_wrong_count"] > 0
        or s["rom_graphics_wrong_count"] > 0
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
