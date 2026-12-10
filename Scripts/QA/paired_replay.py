#!/usr/bin/env python3
"""Generalized paired adversarial controller replay harness for Oracle of Secrets.

Runs an identical JSON scenario (setup writes/warps, controller inputs, WRAM
probes, assertions, and pass/fail predicate) across a landed ROM and one or more
candidate ROMs inside an owned `Scripts/Agents/native_session.py` Mesen2 session.

Supports both:
  - overworld scenarios (map/area/scroll/flank/border/warp checks), and
  - dungeon scenarios (indoor room_id, floor/plane, chute drop landing room,
    water state, minecart track/dismount checks, SwitchRam & WRAM persistence).

For a saved game, use --stop-bookmark to bind the cartridge battery and ROM
to its recorded provenance. A raw SRM or an inventory audit alone has unknown
ancestry. For a Mesen checkpoint use setup.checkpoint (a bookmark JSON, relative
to the scenario or absolute). The runner restores its hash-checked MSS on the
exact cartridge. Its producing paired_replay.json must corroborate a natural
MSS. Normally it is beside the bookmarks directory. If you move the checkpoint,
set setup.checkpoint_receipt to its producer report. Missing ancestry is unknown.
Setup or input writes and warps carry through later bookmarks.

Outputs:
  - `<out-dir>/paired_replay.json` (`schema: "oos.paired_replay.v1"`)
  - `<out-dir>/paired_comparison.png` (top row = start frames, bottom row = outcome frames)
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import subprocess
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
NATIVE_SESSION = REPO_ROOT / "Scripts" / "Agents" / "native_session.py"
MESEN_LAUNCHER = REPO_ROOT / "Scripts" / "Mesen2" / "mesen2_launch_instance.sh"
DEFAULT_SRM_SEED = REPO_ROOT / "Roms" / "SaveStates" / "oos168x" / "oos168x.srm"

SCHEMA_SCENARIO = "oos.paired_replay_scenario.v1"
SCHEMA_REPORT = "oos.paired_replay.v1"

VALID_MODES = ("overworld", "dungeon")
VALID_PROVENANCES = ("natural", "fixture", "warp", "unknown")
VALID_BUTTONS = frozenset(
    {"", "Up", "Down", "Left", "Right", "A", "B", "X", "Y", "L", "R", "Start", "Select"}
)
VALID_OPS = (
    "eq",
    "ne",
    "lt",
    "le",
    "gt",
    "ge",
    "bit_set",
    "bit_clear",
    "in",
    "not_in",
    "between",
)
VALID_WRITE_OPS = ("set", "or", "and")
OVERWORLD_WARP_KINDS = ("overworld", "special_overworld", "overworld_via_room")
DUNGEON_WARP_KINDS = ("dungeon_entrance", "dungeon_room", "chute_drop")
VALID_STEP_KINDS = (
    "hold",
    "tap",
    "wait_until",
    "write",
    "warp",
    "snapshot",
    "check_minecart",
    "walk_dungeon_entrance",
    "check_dungeon_camera",
    "check_chute",
    "check_water",
    "check_wram",
)

# Verified Oracle of Secrets WRAM/SRAM addresses (Core/ram.asm, Core/sram.asm,
# Sprites/Objects/minecart.asm, Sprites/Objects/switch_track.asm)
WRAM = {
    "MOD": 0x7E0010,
    "SUB": 0x7E0011,
    "BRIGHT": 0x7E0013,
    "INDOORS": 0x7E001B,
    "LINK_Y": 0x7E0020,
    "LINK_X": 0x7E0022,
    "LINK_Z": 0x7E0024,
    "FACING": 0x7E002F,
    "MOUNTED": 0x7E0035,
    "LINK_STATE": 0x7E005D,
    "DOORWAY": 0x7E006C,
    "AREA": 0x7E008A,
    "ROOM": 0x7E00A0,
    "PREV_ROOM": 0x7E00A2,
    "FLOOR": 0x7E00A4,
    "CAM_X": 0x7E00E2,
    "CAM_Y": 0x7E00E8,
    "LAYER": 0x7E00EE,
    "CONTINUE_FLAG": 0x7E010A,
    "ENTRANCE": 0x7E010E,
    "SWITCH_RAM": 0x7E0230,
    "ROOM_FLAGS": 0x7E0403,
    "DUNGEON_ID": 0x7E040C,
    "RESPAWN_FLAG": 0x7E04AA,
    "MINECART_TRACK_ROOM": 0x7E0728,
    "MINECART_TRACK_X": 0x7E0768,
    "MINECART_TRACK_Y": 0x7E07A8,
    "MINECART_TRACK_CACHE": 0x7E07E8,
    "MINECART_DIR_CACHE": 0x7E07E9,
    "MINECART_CURRENT": 0x7E07EA,
    "WORLD_FLAG": 0x7E0FFF,
    "SAVED_WORLD": 0x7EF3CA,
    "WATER_STATE": 0x7EF411,
}

FIELD_ALIASES = {
    "room": "room_id",
    "prev_room": "prev_room_id",
    "plane": "layer",
    "x": "link_x",
    "y": "link_y",
    "z": "link_z",
    "sub": "submodule",
}


class ScenarioValidationError(ValueError):
    """Raised when a paired replay scenario JSON spec is malformed."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify(text: str, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "target")[:max_len]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_int(value: Any, *, field: str = "value") -> int:
    if isinstance(value, bool):
        raise ScenarioValidationError(f"{field}: expected integer, got bool")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("$"):
            try:
                return int(text[1:], 16)
            except ValueError as exc:
                raise ScenarioValidationError(f"{field}: invalid hex '{value}'") from exc
        try:
            return int(text, 0)
        except ValueError as exc:
            raise ScenarioValidationError(f"{field}: invalid integer '{value}'") from exc
    raise ScenarioValidationError(f"{field}: expected integer or hex string, got {type(value).__name__}")


def parse_candidate_spec(spec: str) -> tuple[str, Path]:
    if "=" not in spec:
        raise ValueError(f"Candidate '{spec}' must have form label=path")
    label, raw_path = spec.split("=", 1)
    label = label.strip()
    raw_path = raw_path.strip()
    if not label or not raw_path:
        raise ValueError(f"Candidate '{spec}' requires non-empty label and path")
    return label, Path(raw_path).expanduser().resolve()


def _validate_button_expr(button: Any, *, field: str) -> str:
    if not isinstance(button, str):
        raise ScenarioValidationError(f"{field}: button must be a string")
    if not button.strip():
        return ""
    tokens = [tok.strip() for tok in re.split(r"[,+]", button) if tok.strip()]
    for tok in tokens:
        if tok not in VALID_BUTTONS:
            raise ScenarioValidationError(
                f"{field}: unknown button '{tok}' (expected one of {sorted(VALID_BUTTONS - {''})})"
            )
    return ",".join(tokens)


def _validate_write_entry(raw: Any, *, field: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ScenarioValidationError(f"{field}: write entry must be an object")
    addr = parse_int(raw.get("addr"), field=f"{field}.addr")
    if addr < 0 or addr > 0xFFFFFF:
        raise ScenarioValidationError(f"{field}.addr out of 24-bit SNES range: {addr:#x}")
    value = parse_int(raw.get("value"), field=f"{field}.value")
    size = parse_int(raw.get("size", 1), field=f"{field}.size")
    if size not in (1, 2):
        raise ScenarioValidationError(f"{field}.size must be 1 or 2, got {size}")
    op = str(raw.get("op", "set")).strip().lower()
    if op not in VALID_WRITE_OPS:
        raise ScenarioValidationError(f"{field}.op must be one of {VALID_WRITE_OPS}, got '{op}'")
    out: dict[str, Any] = {"addr": addr, "value": value, "size": size, "op": op}
    if "mask" in raw and raw["mask"] is not None:
        out["mask"] = parse_int(raw["mask"], field=f"{field}.mask")
    if raw.get("label"):
        out["label"] = str(raw["label"])
    return out


def _validate_warp(raw: Any, *, mode: str, field: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ScenarioValidationError(f"{field}: warp must be an object")
    kind = str(raw.get("kind") or "").strip().lower()
    if mode == "overworld":
        if not kind:
            if "via_room" in raw and raw["via_room"] is not None:
                kind = "overworld_via_room"
            else:
                area_peek = parse_int(raw["area"], field=f"{field}.area") if "area" in raw else 0
                kind = "special_overworld" if area_peek >= 0x80 else "overworld"
        if kind not in OVERWORLD_WARP_KINDS:
            raise ScenarioValidationError(
                f"{field}.kind '{kind}' invalid for overworld mode (expected {OVERWORLD_WARP_KINDS})"
            )
        out: dict[str, Any] = {"kind": kind}
        if kind == "overworld_via_room":
            out["via_room"] = parse_int(raw.get("via_room"), field=f"{field}.via_room")
            if "area" in raw and raw["area"] is not None:
                out["area"] = parse_int(raw["area"], field=f"{field}.area")
        else:
            area = parse_int(raw.get("area"), field=f"{field}.area")
            if not (0 <= area <= 0xBF):
                raise ScenarioValidationError(f"{field}.area {area:#x} outside 0x00..0xBF")
            parent = parse_int(raw.get("parent", area), field=f"{field}.parent")
            if not (0 <= parent <= 0xBF):
                raise ScenarioValidationError(f"{field}.parent {parent:#x} outside 0x00..0xBF")
            size = parse_int(raw.get("size", 0), field=f"{field}.size")
            if size not in (0, 1, 2, 3):
                raise ScenarioValidationError(f"{field}.size must be 0..3, got {size}")
            out.update({"area": area, "parent": parent, "size": size})
            for coord_key in ("x", "y", "cam_x", "cam_y"):
                if coord_key in raw and raw[coord_key] is not None:
                    out[coord_key] = parse_int(raw[coord_key], field=f"{field}.{coord_key}")
        return out

    # mode == "dungeon"
    if not kind:
        if "entrance" in raw and raw["entrance"] is not None:
            kind = "dungeon_entrance"
        elif "prev_room_id" in raw or "from_room_id" in raw:
            kind = "chute_drop"
        else:
            kind = "dungeon_room"
    if kind not in DUNGEON_WARP_KINDS:
        raise ScenarioValidationError(
            f"{field}.kind '{kind}' invalid for dungeon mode (expected {DUNGEON_WARP_KINDS})"
        )
    room_id = parse_int(raw.get("room_id"), field=f"{field}.room_id")
    if not (0 <= room_id <= 0x1FF):
        raise ScenarioValidationError(f"{field}.room_id {room_id:#x} outside 0x000..0x1FF")
    out = {"kind": kind, "room_id": room_id}
    if kind == "dungeon_entrance":
        entrance = parse_int(raw.get("entrance"), field=f"{field}.entrance")
        if not (0 <= entrance <= 0xFF):
            raise ScenarioValidationError(f"{field}.entrance {entrance:#x} outside 0x00..0xFF")
        out["entrance"] = entrance
    elif kind == "chute_drop":
        prev_raw = raw.get("prev_room_id", raw.get("from_room_id"))
        prev_room = parse_int(prev_raw, field=f"{field}.prev_room_id")
        if not (0 <= prev_room <= 0x1FF):
            raise ScenarioValidationError(f"{field}.prev_room_id {prev_room:#x} outside 0x000..0x1FF")
        out["prev_room_id"] = prev_room
    if "floor" in raw and raw["floor"] is not None:
        floor = parse_int(raw["floor"], field=f"{field}.floor")
        if not (-128 <= floor <= 127):
            raise ScenarioValidationError(f"{field}.floor {floor} outside -128..127")
        out["floor"] = floor
    plane_raw = raw.get("plane", raw.get("layer"))
    if plane_raw is not None:
        plane = parse_int(plane_raw, field=f"{field}.plane")
        if plane not in (0, 1):
            raise ScenarioValidationError(f"{field}.plane must be 0 or 1, got {plane}")
        out["plane"] = plane
    for coord_key in ("x", "y", "lx", "ly"):
        if coord_key in raw and raw[coord_key] is not None:
            out[coord_key] = parse_int(raw[coord_key], field=f"{field}.{coord_key}")
    if "water_state" in raw and raw["water_state"] is not None:
        ws = parse_int(raw["water_state"], field=f"{field}.water_state")
        if not (0 <= ws <= 0xFF):
            raise ScenarioValidationError(f"{field}.water_state {ws:#x} outside 0x00..0xFF")
        out["water_state"] = ws
    if "minecart_track" in raw and raw["minecart_track"] is not None:
        tr = parse_int(raw["minecart_track"], field=f"{field}.minecart_track")
        if not (0 <= tr <= 0x1F):
            raise ScenarioValidationError(f"{field}.minecart_track {tr} outside 0..31")
        out["minecart_track"] = tr
        for mkey in ("minecart_room", "minecart_x", "minecart_y"):
            if mkey in raw and raw[mkey] is not None:
                out[mkey] = parse_int(raw[mkey], field=f"{field}.{mkey}")
    return out


def _validate_atomic_check(raw: Any, *, field: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ScenarioValidationError(f"{field}: check must be an object")
    has_field = bool(str(raw.get("field") or "").strip())
    has_addr = raw.get("addr") is not None
    if has_field == has_addr:
        raise ScenarioValidationError(f"{field}: specify exactly one of 'field' or 'addr'")
    op = str(raw.get("op") or "").strip().lower()
    if op not in VALID_OPS:
        raise ScenarioValidationError(f"{field}.op '{op}' must be one of {VALID_OPS}")
    if "value" not in raw:
        raise ScenarioValidationError(f"{field}: missing 'value'")

    val = raw["value"]
    if op == "between":
        if not isinstance(val, (list, tuple)) or len(val) != 2:
            raise ScenarioValidationError(f"{field}.value for 'between' must be [lo, hi]")
        norm_val: Any = [parse_int(val[0], field=f"{field}.value[0]"), parse_int(val[1], field=f"{field}.value[1]")]
    elif op in ("in", "not_in"):
        if not isinstance(val, (list, tuple)) or not val:
            raise ScenarioValidationError(f"{field}.value for '{op}' must be a non-empty list")
        norm_val = [parse_int(v, field=f"{field}.value") if isinstance(v, (int, str)) else v for v in val]
    elif isinstance(val, bool):
        norm_val = val
    elif isinstance(val, (int, str)):
        norm_val = parse_int(val, field=f"{field}.value")
    else:
        norm_val = val

    out: dict[str, Any] = {"op": op, "value": norm_val}
    if has_field:
        out["field"] = str(raw["field"]).strip()
    else:
        addr = parse_int(raw["addr"], field=f"{field}.addr")
        size = parse_int(raw.get("size", 1), field=f"{field}.size")
        if size not in (1, 2):
            raise ScenarioValidationError(f"{field}.size must be 1 or 2")
        out["addr"] = addr
        out["size"] = size
    if "mask" in raw and raw["mask"] is not None:
        out["mask"] = parse_int(raw["mask"], field=f"{field}.mask")
    if raw.get("name"):
        out["name"] = str(raw["name"])
    if raw.get("phase"):
        out["phase"] = str(raw["phase"])
    if raw.get("delta_from"):
        out["delta_from"] = str(raw["delta_from"])
    return out


def _validate_predicate(raw: Any, *, field: str) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw:
        raise ScenarioValidationError(f"{field}: predicate must be a non-empty object")
    if "all" in raw:
        items = raw["all"]
        if not isinstance(items, list) or not items:
            raise ScenarioValidationError(f"{field}.all must be a non-empty list")
        return {"all": [_validate_predicate(it, field=f"{field}.all[{i}]") for i, it in enumerate(items)]}
    if "any" in raw:
        items = raw["any"]
        if not isinstance(items, list) or not items:
            raise ScenarioValidationError(f"{field}.any must be a non-empty list")
        return {"any": [_validate_predicate(it, field=f"{field}.any[{i}]") for i, it in enumerate(items)]}
    if "not" in raw:
        return {"not": _validate_predicate(raw["not"], field=f"{field}.not")}
    if "all_assertions_pass" in raw:
        if not isinstance(raw["all_assertions_pass"], bool):
            raise ScenarioValidationError(f"{field}.all_assertions_pass must be boolean")
        return {"all_assertions_pass": raw["all_assertions_pass"]}
    return _validate_atomic_check(raw, field=field)


def _validate_step(raw: Any, *, mode: str, idx: int) -> dict[str, Any]:
    field = f"input_steps[{idx}]"
    if not isinstance(raw, dict):
        raise ScenarioValidationError(f"{field}: step must be an object")
    kind = str(raw.get("kind") or "hold").strip().lower()
    if kind not in VALID_STEP_KINDS:
        raise ScenarioValidationError(f"{field}.kind '{kind}' must be one of {VALID_STEP_KINDS}")

    out: dict[str, Any] = {"kind": kind}
    if raw.get("label"):
        out["label"] = str(raw["label"])

    if kind == "hold":
        out["button"] = _validate_button_expr(raw.get("button", ""), field=f"{field}.button")
        frames = parse_int(raw.get("frames"), field=f"{field}.frames")
        if frames <= 0:
            raise ScenarioValidationError(f"{field}.frames must be > 0")
        out["frames"] = frames
        step = parse_int(raw.get("step", 2), field=f"{field}.step")
        if step <= 0:
            raise ScenarioValidationError(f"{field}.step must be > 0")
        out["step"] = step
        if raw.get("stop_when") is not None:
            out["stop_when"] = _validate_predicate(raw["stop_when"], field=f"{field}.stop_when")
    elif kind == "tap":
        out["button"] = _validate_button_expr(raw.get("button", ""), field=f"{field}.button")
        if not out["button"]:
            raise ScenarioValidationError(f"{field}.button must be non-empty for tap")
        out["hold"] = parse_int(raw.get("hold", 4), field=f"{field}.hold")
        out["settle"] = parse_int(raw.get("settle", 10), field=f"{field}.settle")
        if out["hold"] <= 0 or out["settle"] < 0:
            raise ScenarioValidationError(f"{field}: require hold > 0 and settle >= 0")
    elif kind == "wait_until":
        out["predicate"] = _validate_predicate(raw.get("predicate"), field=f"{field}.predicate")
        out["max_frames"] = parse_int(raw.get("max_frames", 240), field=f"{field}.max_frames")
        out["step"] = parse_int(raw.get("step", 4), field=f"{field}.step")
        if out["max_frames"] <= 0 or out["step"] <= 0:
            raise ScenarioValidationError(f"{field}: require max_frames > 0 and step > 0")
    elif kind == "write":
        out.update(_validate_write_entry(raw, field=field))
    elif kind == "warp":
        warp_src = raw.get("warp", raw)
        out["warp"] = _validate_warp(warp_src, mode=mode, field=f"{field}.warp")
    elif kind == "snapshot":
        if not out.get("label"):
            out["label"] = f"snap-{idx}"
    elif kind in ("walk_dungeon_entrance", "check_dungeon_camera"):
        if mode != "dungeon":
            raise ScenarioValidationError(f"{field}: {kind} requires dungeon mode")
        room = parse_int(raw.get("room"), field=f"{field}.room")
        if not 0 <= room <= 0xFFFF:
            raise ScenarioValidationError(f"{field}.room outside 0..65535")
        out["room"] = room
        if kind == "walk_dungeon_entrance":
            entrance = parse_int(raw.get("entrance"), field=f"{field}.entrance")
            button = raw.get("button", "Up")
            if not 0 <= entrance <= 255 or button not in ("Up", "Down", "Left", "Right"):
                raise ScenarioValidationError(f"{field}: require entrance byte and cardinal button")
            out.update(entrance=entrance, button=button)
            out["max_frames"] = parse_int(raw.get("max_frames", 360), field=f"{field}.max_frames")
            if out["max_frames"] <= 0:
                raise ScenarioValidationError(f"{field}.max_frames must be positive")
    elif kind == "check_minecart":
        if mode != "dungeon":
            raise ScenarioValidationError(f"{field}: check_minecart is only valid in dungeon mode")
        if "track" in raw and raw["track"] is not None:
            tr = parse_int(raw["track"], field=f"{field}.track")
            if not (0 <= tr <= 0x1F):
                raise ScenarioValidationError(f"{field}.track outside 0..31")
            out["track"] = tr
        for bkey in ("expect_mounted", "expect_cart_present"):
            if bkey in raw and raw[bkey] is not None:
                if not isinstance(raw[bkey], bool):
                    raise ScenarioValidationError(f"{field}.{bkey} must be boolean")
                out[bkey] = raw[bkey]
        if "expect_room" in raw and raw["expect_room"] is not None:
            out["expect_room"] = parse_int(raw["expect_room"], field=f"{field}.expect_room")
    elif kind == "check_chute":
        if mode != "dungeon":
            raise ScenarioValidationError(f"{field}: check_chute is only valid in dungeon mode")
        out["expect_room"] = parse_int(raw.get("expect_room"), field=f"{field}.expect_room")
        if "expect_floor" in raw and raw["expect_floor"] is not None:
            out["expect_floor"] = parse_int(raw["expect_floor"], field=f"{field}.expect_floor")
        if "expect_plane" in raw and raw["expect_plane"] is not None:
            out["expect_plane"] = parse_int(raw["expect_plane"], field=f"{field}.expect_plane")
    elif kind == "check_water":
        if mode != "dungeon":
            raise ScenarioValidationError(f"{field}: check_water is only valid in dungeon mode")
        out["expect_water_state"] = parse_int(
            raw.get("expect_water_state"), field=f"{field}.expect_water_state"
        )
        if "mask" in raw and raw["mask"] is not None:
            out["mask"] = parse_int(raw["mask"], field=f"{field}.mask")
    elif kind == "check_wram":
        out["check"] = _validate_atomic_check(raw.get("check", raw), field=f"{field}.check")
    return out


def validate_scenario(raw: Any) -> dict[str, Any]:
    """Validate and normalize a paired replay scenario JSON spec."""
    if not isinstance(raw, dict):
        raise ScenarioValidationError("Scenario JSON root must be an object")

    schema = str(raw.get("schema") or SCHEMA_SCENARIO)
    if schema != SCHEMA_SCENARIO:
        raise ScenarioValidationError(f"Unsupported scenario schema '{schema}' (expected '{SCHEMA_SCENARIO}')")

    title = str(raw.get("title") or "").strip()
    if not title:
        raise ScenarioValidationError("Scenario requires a non-empty 'title'")

    mode = str(raw.get("mode") or "").strip().lower()
    if mode not in VALID_MODES:
        raise ScenarioValidationError(f"Scenario 'mode' must be one of {VALID_MODES}, got '{mode}'")

    srm_seed = str(raw.get("srm_seed") or "").strip() or None
    stop = str(raw.get("stop") or "").strip() or None
    stop_bookmark = str(raw.get("stop_bookmark") or "").strip() or None
    deadline = parse_int(raw.get("deadline", 180), field="deadline")
    if deadline <= 0:
        raise ScenarioValidationError("deadline must be > 0")

    raw_setup = raw.get("setup")
    if not isinstance(raw_setup, dict):
        raise ScenarioValidationError("Scenario requires a 'setup' object")

    writes = [
        _validate_write_entry(w, field=f"setup.writes[{i}]")
        for i, w in enumerate(raw_setup.get("writes") or [])
    ]
    checkpoint = str(raw_setup.get("checkpoint") or "").strip() or None
    checkpoint_receipt = str(raw_setup.get("checkpoint_receipt") or "").strip() or None
    if checkpoint_receipt and not checkpoint:
        raise ScenarioValidationError("setup.checkpoint_receipt requires a checkpoint")
    if checkpoint and (raw_setup.get("from_file_select") or stop_bookmark or stop or srm_seed):
        raise ScenarioValidationError("setup.checkpoint is an alternative to a file-select battery seed")
    warp = None
    if raw_setup.get("warp") is not None:
        warp = _validate_warp(raw_setup["warp"], mode=mode, field="setup.warp")
    elif not writes and not checkpoint and raw_setup.get("from_file_select") is not True:
        raise ScenarioValidationError("setup requires from_file_select, checkpoint, warp, or explicit writes")
    if raw_setup.get("from_file_select") is True and (writes or warp):
        raise ScenarioValidationError("from_file_select requires a controller-only setup")

    from_file_select = raw_setup.get("from_file_select") is True
    provenance = raw_setup.get("provenance")
    if provenance is not None:
        provenance = str(provenance).strip().lower()
    if provenance is not None and provenance not in VALID_PROVENANCES:
        raise ScenarioValidationError(
            f"setup.provenance '{provenance}' must be one of {VALID_PROVENANCES}"
        )

    extra_probes: dict[str, dict[str, Any]] = {}
    raw_probes = raw_setup.get("extra_probes") or {}
    if not isinstance(raw_probes, dict):
        raise ScenarioValidationError("setup.extra_probes must be an object")
    for pname, pspec in raw_probes.items():
        if not isinstance(pspec, dict):
            raise ScenarioValidationError(f"setup.extra_probes.{pname} must be an object")
        addr = parse_int(pspec.get("addr"), field=f"setup.extra_probes.{pname}.addr")
        size = parse_int(pspec.get("size", 1), field=f"setup.extra_probes.{pname}.size")
        if size not in (1, 2):
            raise ScenarioValidationError(f"setup.extra_probes.{pname}.size must be 1 or 2")
        p_out: dict[str, Any] = {"addr": addr, "size": size}
        if "mask" in pspec and pspec["mask"] is not None:
            p_out["mask"] = parse_int(pspec["mask"], field=f"setup.extra_probes.{pname}.mask")
        extra_probes[str(pname)] = p_out

    raw_steps = raw.get("input_steps")
    if raw_steps is None:
        raw_steps = raw.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ScenarioValidationError("Scenario requires a non-empty 'input_steps' list")
    input_steps = [_validate_step(st, mode=mode, idx=i) for i, st in enumerate(raw_steps)]

    if from_file_select and any(step["kind"] in ("warp", "write") for step in input_steps):
        raise ScenarioValidationError("from_file_select runs must use controller input throughout")

    raw_assertions = raw.get("wram_assertions")
    if raw_assertions is None:
        raw_assertions = raw.get("assertions") or []
    if not isinstance(raw_assertions, list):
        raise ScenarioValidationError("'wram_assertions' must be a list")
    wram_assertions = [
        _validate_atomic_check(a, field=f"wram_assertions[{i}]")
        for i, a in enumerate(raw_assertions)
    ]

    raw_pred = raw.get("pass_predicate", raw.get("predicate"))
    pass_predicate = (
        _validate_predicate(raw_pred, field="pass_predicate")
        if raw_pred is not None
        else None
    )

    return {
        "schema": SCHEMA_SCENARIO,
        "title": title,
        "mode": mode,
        "srm_seed": srm_seed,
        "stop": stop,
        "stop_bookmark": stop_bookmark,
        "deadline": deadline,
        "setup": {
            "from_file_select": from_file_select,
            "checkpoint": checkpoint,
            "checkpoint_receipt": checkpoint_receipt,
            "writes": writes,
            "warp": warp,
            "extra_probes": extra_probes,
            "provenance": provenance,
            "bookmark_label": str(raw_setup.get("bookmark_label") or f"{title} start"),
        },
        "input_steps": input_steps,
        "wram_assertions": wram_assertions,
        "pass_predicate": pass_predicate,
    }


def load_scenario(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    scenario = validate_scenario(raw)
    for field in ("checkpoint", "checkpoint_receipt"):
        if scenario["setup"][field]:
            source = Path(scenario["setup"][field]).expanduser()
            scenario["setup"][field] = str((path.parent / source).resolve())
    return scenario


# ---------------------------------------------------------------------------
# Pure assertion & predicate evaluation (offline-testable, no Mesen required)
# ---------------------------------------------------------------------------

def _resolve_target_value(state: dict[str, Any], check: dict[str, Any]) -> Any:
    if "field" in check:
        key = check["field"]
        parts = key.split(".")
        if len(parts) == 1:
            canonical = FIELD_ALIASES.get(key, key)
            if canonical in state:
                val = state[canonical]
            elif key in state:
                val = state[key]
            elif isinstance(state.get("extra"), dict) and key in state["extra"]:
                val = state["extra"][key]
            else:
                raise KeyError(f"Field '{key}' not found in sampled state")
        else:
            cur: Any = state
            for part in parts:
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                elif isinstance(cur, dict) and FIELD_ALIASES.get(part) in cur:
                    cur = cur[FIELD_ALIASES[part]]
                else:
                    raise KeyError(f"Nested field '{key}' missing segment '{part}'")
            val = cur
    else:
        addr = int(check["addr"])
        hex_key = f"0x{addr:06X}"
        wram_map = state.get("wram") or {}
        if hex_key in wram_map:
            val = wram_map[hex_key]
        elif str(addr) in wram_map:
            val = wram_map[str(addr)]
        else:
            raise KeyError(f"WRAM address {hex_key} not captured in state")

    if "mask" in check and check["mask"] is not None:
        val = int(val) & int(check["mask"])
    return val


def _apply_op(op: str, actual: Any, expected: Any) -> bool:
    if op == "eq":
        return actual == expected
    if op == "ne":
        return actual != expected
    if op == "lt":
        return actual < expected
    if op == "le":
        return actual <= expected
    if op == "gt":
        return actual > expected
    if op == "ge":
        return actual >= expected
    if op == "bit_set":
        return (int(actual) & int(expected)) == int(expected)
    if op == "bit_clear":
        return (int(actual) & int(expected)) == 0
    if op == "in":
        return actual in expected
    if op == "not_in":
        return actual not in expected
    if op == "between":
        return expected[0] <= actual <= expected[1]
    raise ValueError(f"Unknown operator '{op}'")


def _select_phase_state(context: dict[str, Any], phase_name: str | None) -> dict[str, Any]:
    if not phase_name or phase_name == "final":
        return context.get("final") or context
    if phase_name == "initial":
        return context.get("initial") or context
    phases = context.get("phases") or {}
    if phase_name in phases:
        return phases[phase_name]
    raise KeyError(f"Phase '{phase_name}' not found in replay context")


def evaluate_assertion(check: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Evaluate one atomic WRAM/state assertion against a replay context."""
    target_desc = check.get("field") or f"0x{int(check['addr']):06X}"
    phase = check.get("phase") or "final"
    result: dict[str, Any] = {
        "name": check.get("name") or f"{phase}.{target_desc} {check['op']} {check['value']}",
        "target": target_desc,
        "phase": phase,
        "op": check["op"],
        "expected": check["value"],
        "actual": None,
        "passed": False,
    }
    try:
        state = _select_phase_state(context, phase)
        actual = _resolve_target_value(state, check)
        if check.get("delta_from"):
            base_state = _select_phase_state(context, check["delta_from"])
            base_val = _resolve_target_value(base_state, check)
            actual = actual - base_val
            result["delta_from"] = check["delta_from"]
        result["actual"] = actual
        result["passed"] = bool(_apply_op(check["op"], actual, check["value"]))
    except KeyError as exc:
        result["error"] = str(exc)
        result["passed"] = False
    return result


def evaluate_assertions(
    assertions: list[dict[str, Any]], context: dict[str, Any]
) -> list[dict[str, Any]]:
    return [evaluate_assertion(a, context) for a in assertions]


def evaluate_predicate(
    predicate: dict[str, Any] | None, context: dict[str, Any]
) -> tuple[bool, dict[str, Any]]:
    """Evaluate a composable pass/fail predicate tree against a replay context."""
    if predicate is None:
        a_results = context.get("assertions") or []
        passed = all(bool(a.get("passed")) for a in a_results)
        return passed, {"kind": "default_all_assertions", "passed": passed, "count": len(a_results)}

    if "all" in predicate:
        children = [evaluate_predicate(child, context) for child in predicate["all"]]
        passed = all(ok for ok, _ in children)
        return passed, {"kind": "all", "passed": passed, "children": [tr for _, tr in children]}

    if "any" in predicate:
        children = [evaluate_predicate(child, context) for child in predicate["any"]]
        passed = any(ok for ok, _ in children)
        return passed, {"kind": "any", "passed": passed, "children": [tr for _, tr in children]}

    if "not" in predicate:
        child_ok, child_tr = evaluate_predicate(predicate["not"], context)
        return (not child_ok), {"kind": "not", "passed": not child_ok, "child": child_tr}

    if "all_assertions_pass" in predicate:
        a_results = context.get("assertions") or []
        all_ok = all(bool(a.get("passed")) for a in a_results)
        passed = all_ok if predicate["all_assertions_pass"] else (not all_ok)
        return passed, {"kind": "all_assertions_pass", "passed": passed, "all_ok": all_ok}

    res = evaluate_assertion(predicate, context)
    return bool(res["passed"]), {"kind": "atomic", **res}


# ---------------------------------------------------------------------------
# Comparison strip composition (Pillow, offline-testable)
# ---------------------------------------------------------------------------

def _load_pil_image(source: Path | bytes):
    from PIL import Image

    if isinstance(source, (bytes, bytearray)):
        return Image.open(io.BytesIO(source)).convert("RGB")
    return Image.open(source).convert("RGB")


def _load_font(size: int):
    from PIL import ImageFont

    for candidate in (
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/SFNSMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ):
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def compose_comparison_strip(
    entries: list[dict[str, Any]],
    out_path: Path,
    *,
    title: str,
    mode: str,
) -> dict[str, Any]:
    """Compose a 2-row comparison PNG (top = start frames, bottom = outcome frames)."""
    from PIL import Image, ImageDraw

    if not entries:
        raise ValueError("compose_comparison_strip requires at least one entry")

    loaded: list[tuple[dict[str, Any], Any, Any]] = []
    for entry in entries:
        start_im = _load_pil_image(entry["start_png"])
        end_im = _load_pil_image(entry["end_png"])
        loaded.append((entry, start_im, end_im))

    frame_w, frame_h = loaded[0][1].size
    norm: list[tuple[dict[str, Any], Any, Any]] = []
    for entry, s_im, e_im in loaded:
        if s_im.size != (frame_w, frame_h):
            s_im = s_im.resize((frame_w, frame_h), Image.NEAREST)
        if e_im.size != (frame_w, frame_h):
            e_im = e_im.resize((frame_w, frame_h), Image.NEAREST)
        norm.append((entry, s_im, e_im))

    cols = len(norm)
    pad = 10
    title_h = 34
    hdr_h = 34
    row_gap = 12
    total_w = pad + cols * (frame_w + pad)
    total_h = title_h + pad + 2 * (hdr_h + frame_h) + row_gap + pad

    canvas = Image.new("RGB", (total_w, total_h), (14, 18, 28))
    draw = ImageDraw.Draw(canvas)
    title_font = _load_font(13)
    hdr_font = _load_font(11)
    sub_font = _load_font(10)

    # Top title banner
    draw.rectangle((0, 0, total_w - 1, title_h - 1), fill=(24, 32, 48))
    mode_tag = mode.upper()
    pass_count = sum(1 for e, _, _ in norm if e.get("passed"))
    banner = f"[{mode_tag}] {title}  ({pass_count}/{cols} pass)"
    draw.text((pad, 9), banner, fill=(240, 245, 255), font=title_font)

    row_y_top = title_h + pad
    row_y_bot = row_y_top + hdr_h + frame_h + row_gap

    for col_idx, (entry, s_im, e_im) in enumerate(norm):
        x0 = pad + col_idx * (frame_w + pad)
        label = str(entry.get("label") or f"Target {col_idx}")
        sha_short = str(entry.get("rom_sha256") or "")[:8]
        start_sub = str(entry.get("start_subtitle") or "START")
        end_sub = str(entry.get("end_subtitle") or "OUTCOME")
        passed = bool(entry.get("passed"))

        # Top row: START frame
        draw.rectangle(
            (x0 - 1, row_y_top - 1, x0 + frame_w, row_y_top + hdr_h + frame_h),
            outline=(84, 104, 138),
        )
        draw.rectangle(
            (x0, row_y_top, x0 + frame_w - 1, row_y_top + hdr_h - 1),
            fill=(28, 38, 56),
        )
        top_title = f"START · {label}" + (f" ({sha_short})" if sha_short else "")
        draw.text((x0 + 6, row_y_top + 4), top_title[:38], fill=(235, 242, 255), font=hdr_font)
        draw.text((x0 + 6, row_y_top + 19), start_sub[:42], fill=(165, 185, 215), font=sub_font)
        canvas.paste(s_im, (x0, row_y_top + hdr_h))

        # Bottom row: OUTCOME frame
        badge_fill = (24, 96, 52) if passed else (128, 32, 36)
        border_col = (72, 180, 108) if passed else (216, 76, 82)
        verdict = "PASS" if passed else "FAIL"
        draw.rectangle(
            (x0 - 1, row_y_bot - 1, x0 + frame_w, row_y_bot + hdr_h + frame_h),
            outline=border_col,
        )
        draw.rectangle(
            (x0, row_y_bot, x0 + frame_w - 1, row_y_bot + hdr_h - 1),
            fill=badge_fill,
        )
        bot_title = f"{verdict} · {label}"
        draw.text((x0 + 6, row_y_bot + 4), bot_title[:38], fill=(250, 252, 255), font=hdr_font)
        draw.text((x0 + 6, row_y_bot + 19), end_sub[:42], fill=(225, 235, 245), font=sub_font)
        canvas.paste(e_im, (x0, row_y_bot + hdr_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return {
        "path": str(out_path),
        "width": total_w,
        "height": total_h,
        "columns": cols,
    }


# ---------------------------------------------------------------------------
# Live headless Mesen2 execution helpers
# ---------------------------------------------------------------------------

def _import_mesen_bridge():
    if not os.environ.get("MESEN2_OOS_ROOT") and not (REPO_ROOT.parent / "mesen2-oos").is_dir():
        os.environ["MESEN2_OOS_ROOT"] = str(Path.home() / "src" / "hobby" / "mesen2-oos")
    client_dir = str(REPO_ROOT / "Scripts" / "Mesen2")
    if client_dir not in sys.path:
        sys.path.insert(0, client_dir)
    from mesen2_client_lib.bridge import MesenBridge  # noqa: E402

    class ReplayBridge(MesenBridge):
        # The generic client's convenience reads substitute zero on error. A lost
        # read of a key, mask or room byte cannot stand in for an observation.
        def _read_exact(self, address, size):
            block = self.read_block(address, size)
            if len(block) != size:
                raise RuntimeError(f"Incomplete {size}-byte replay observation at ${address:06X}")
            return int.from_bytes(block, "little")

        def read_memory(self, address):
            return self._read_exact(address, 1)

        def read_memory16(self, address):
            return self._read_exact(address, 2)

    return ReplayBridge


def _is_paused(bridge) -> bool:
    reply = bridge.send_command("STATE")
    if not reply.get("success"):
        return False
    data = reply.get("data", {})
    if isinstance(data, str):
        data = json.loads(data)
    return data.get("paused") is True


def _pause_wait(bridge, timeout: float = 5.0) -> None:
    if _is_paused(bridge):
        return
    bridge.pause()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if _is_paused(bridge):
            return
        time.sleep(0.01)
    raise RuntimeError("Timed out waiting for Mesen pause")


def _frame_count(bridge) -> int:
    val = bridge.get_rom_info().get("frameCount", 0)
    return int(val, 0) if isinstance(val, str) else int(val)


def _step_frames(bridge, count: int = 1, buttons: str = "") -> None:
    _pause_wait(bridge)
    r_in = bridge.send_command("INPUT", {"buttons": buttons, "frames": "0", "player": "0"})
    if not r_in.get("success"):
        raise RuntimeError(f"INPUT({buttons!r}) rejected: {r_in}")
    before = _frame_count(bridge)
    r_fr = bridge.send_command("FRAME", {"count": str(count)})
    if not r_fr.get("success"):
        raise RuntimeError(f"FRAME({count}) rejected: {r_fr}")
    end = time.monotonic() + max(8.0, count / 10.0)
    while time.monotonic() < end:
        if _frame_count(bridge) >= before + count and _is_paused(bridge):
            break
        time.sleep(0.005)
    else:
        raise RuntimeError(f"FRAME({count}) timed out")
    if buttons and not bridge.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"}).get("success"):
        raise RuntimeError(f"Failed to release {buttons!r} after advancing {count} frames")


def _tap(bridge, button: str, hold: int = 4, settle: int = 10) -> None:
    _step_frames(bridge, 2)
    _step_frames(bridge, hold, button)
    if settle > 0:
        _step_frames(bridge, settle)


def _wait_until(bridge, pred, max_frames: int, step: int, label: str) -> int:
    spent = 0
    while spent < max_frames:
        if pred():
            return spent
        chunk = min(step, max_frames - spent)
        _step_frames(bridge, chunk)
        spent += chunk
    if pred():
        return spent
    raise RuntimeError(
        f"Timeout waiting for {label}: mod={bridge.read_memory(WRAM['MOD']):02X} "
        f"sub={bridge.read_memory(WRAM['SUB']):02X} area={bridge.read_memory(WRAM['AREA']):02X} "
        f"room={bridge.read_memory16(WRAM['ROOM']):04X}"
    )


def _apply_write(bridge, entry: dict[str, Any]) -> None:
    addr = int(entry["addr"])
    val = int(entry["value"])
    size = int(entry.get("size", 1))
    op = entry.get("op", "set")
    if op != "set":
        cur = bridge.read_memory16(addr) if size == 2 else bridge.read_memory(addr)
        if op == "or":
            val = cur | val
        elif op == "and":
            val = cur & val
    if size == 2:
        bridge.write_memory16(addr, val & 0xFFFF)
    else:
        bridge.write_memory(addr, val & 0xFF)


def _read_minecart_sprites(bridge) -> list[dict[str, int]]:
    carts: list[dict[str, int]] = []
    for slot in range(16):
        st = bridge.read_memory(0x7E0DD0 + slot)
        kind = bridge.read_memory(0x7E0E20 + slot)
        if st and kind == 0xA3:
            carts.append(
                {
                    "slot": slot,
                    "state": st,
                    "subtype": bridge.read_memory(0x7E0E30 + slot),
                    "action": bridge.read_memory(0x7E0D80 + slot),
                    "direction": bridge.read_memory(0x7E0DE0 + slot),
                    "floor": bridge.read_memory(0x7E0F20 + slot),
                    "x": bridge.read_memory(0x7E0D10 + slot) | (bridge.read_memory(0x7E0D30 + slot) << 8),
                    "y": bridge.read_memory(0x7E0D00 + slot) | (bridge.read_memory(0x7E0D20 + slot) << 8),
                }
            )
    return carts


def sample_state(
    bridge,
    scenario: dict[str, Any],
    *,
    extra_addrs: set[tuple[int, int]] | None = None,
) -> dict[str, Any]:
    """Read normalized overworld/dungeon/minecart/water/WRAM state from MesenBridge."""
    room = bridge.read_memory16(WRAM["ROOM"])
    prev_room = bridge.read_memory16(WRAM["PREV_ROOM"])
    link_x = bridge.read_memory16(WRAM["LINK_X"])
    link_y = bridge.read_memory16(WRAM["LINK_Y"])
    bx, by = (room & 0x0F) * 512, (room >> 4) * 512
    floor_raw = bridge.read_memory(WRAM["FLOOR"])
    floor_signed = floor_raw - 256 if floor_raw >= 128 else floor_raw

    state: dict[str, Any] = {
        "module": bridge.read_memory(WRAM["MOD"]),
        "submodule": bridge.read_memory(WRAM["SUB"]),
        "brightness": bridge.read_memory(WRAM["BRIGHT"]),
        "indoors": bridge.read_memory(WRAM["INDOORS"]),
        "area": bridge.read_memory(WRAM["AREA"]),
        "room_id": room,
        "prev_room_id": prev_room,
        "floor": floor_signed,
        "layer": bridge.read_memory(WRAM["LAYER"]),
        "link_x": link_x,
        "link_y": link_y,
        "link_z": bridge.read_memory16(WRAM["LINK_Z"]),
        "lx": link_x - bx,
        "ly": link_y - by,
        "cam_x": bridge.read_memory16(WRAM["CAM_X"]),
        "cam_y": bridge.read_memory16(WRAM["CAM_Y"]),
        "facing": bridge.read_memory(WRAM["FACING"]),
        "mounted": bridge.read_memory(WRAM["MOUNTED"]),
        "link_state": bridge.read_memory(WRAM["LINK_STATE"]),
        "doorway": bridge.read_memory(WRAM["DOORWAY"]),
        "room_flags": bridge.read_memory(WRAM["ROOM_FLAGS"]),
        "dungeon_id": bridge.read_memory(WRAM["DUNGEON_ID"]),
        "water_state": bridge.read_memory(WRAM["WATER_STATE"]),
        "world": bridge.read_memory(WRAM["SAVED_WORLD"]),
        "frame": _frame_count(bridge),
        "extra": {},
        "wram": {},
    }

    if scenario["mode"] == "dungeon":
        from campaign_progression import capture_d4_observer

        state["d4"] = capture_d4_observer(bridge.read_memory)
        track_cache = bridge.read_memory(WRAM["MINECART_TRACK_CACHE"])
        warp_cfg = (scenario.get("setup") or {}).get("warp") or {}
        track_idx = int(warp_cfg.get("minecart_track", track_cache)) & 0x1F
        carts = _read_minecart_sprites(bridge)
        state["minecart"] = {
            "mounted": bool(state["mounted"]),
            "track_cache": track_cache,
            "dir_cache": bridge.read_memory(WRAM["MINECART_DIR_CACHE"]),
            "current_slot": bridge.read_memory(WRAM["MINECART_CURRENT"]),
            "track_index": track_idx,
            "track_room": bridge.read_memory16(WRAM["MINECART_TRACK_ROOM"] + track_idx * 2),
            "track_x": bridge.read_memory16(WRAM["MINECART_TRACK_X"] + track_idx * 2),
            "track_y": bridge.read_memory16(WRAM["MINECART_TRACK_Y"] + track_idx * 2),
            "switch_ram_0": bridge.read_memory(WRAM["SWITCH_RAM"]),
            "switch_ram_1": bridge.read_memory(WRAM["SWITCH_RAM"] + 1),
            "cart_count": len(carts),
            "carts": carts,
        }

    for pname, pspec in (scenario["setup"].get("extra_probes") or {}).items():
        addr = int(pspec["addr"])
        size = int(pspec.get("size", 1))
        val = bridge.read_memory16(addr) if size == 2 else bridge.read_memory(addr)
        if pspec.get("mask") is not None:
            val &= int(pspec["mask"])
        state["extra"][pname] = val
        state["wram"][f"0x{addr:06X}"] = val

    for addr, size in sorted(extra_addrs or ()):
        val = bridge.read_memory16(addr) if size == 2 else bridge.read_memory(addr)
        state["wram"][f"0x{addr:06X}"] = val

    return state


def _collect_referenced_addrs(scenario: dict[str, Any]) -> set[tuple[int, int]]:
    addrs: set[tuple[int, int]] = set()

    def walk_pred(pred: Any) -> None:
        if not isinstance(pred, dict):
            return
        if "all" in pred:
            for item in pred["all"]:
                walk_pred(item)
        elif "any" in pred:
            for item in pred["any"]:
                walk_pred(item)
        elif "not" in pred:
            walk_pred(pred["not"])
        elif "addr" in pred:
            addrs.add((int(pred["addr"]), int(pred.get("size", 1))))

    for a in scenario.get("wram_assertions") or []:
        if "addr" in a:
            addrs.add((int(a["addr"]), int(a.get("size", 1))))
    walk_pred(scenario.get("pass_predicate"))
    for st in scenario.get("input_steps") or []:
        if st.get("stop_when"):
            walk_pred(st["stop_when"])
        if st.get("predicate"):
            walk_pred(st["predicate"])
        if st.get("check") and "addr" in st["check"]:
            addrs.add((int(st["check"]["addr"]), int(st["check"].get("size", 1))))
    return addrs


def dungeon_camera_sample(bridge) -> dict[str, Any]:
    """Read Link's signed screen position and the camera state used at dungeon edges."""
    def word(offset):
        return bridge.read_memory16(0x7E0000 + offset)

    def displacement(position, scroll):
        return ((position - scroll + 0x8000) & 0xFFFF) - 0x8000

    x, y = word(0x22), word(0x20)
    cam_x, cam_y = word(0xE2), word(0xE8)
    sx, sy = displacement(x, cam_x), displacement(y, cam_y)
    return {
        "module": bridge.read_memory(WRAM["MOD"]), "submodule": bridge.read_memory(WRAM["SUB"]),
        "indoors": bridge.read_memory(WRAM["INDOORS"]), "room": word(0xA0),
        "entrance": bridge.read_memory(WRAM["ENTRANCE"]),
        "link_x": x, "link_y": y, "cam_x": cam_x, "cam_y": cam_y,
        "screen_x": sx, "screen_y": sy,
        # A sprite can straddle an edge. Reject a fully off-screen Link at rest.
        "on_screen": -15 <= sx <= 255 and -15 <= sy <= 223,
        "quadrant_x": bridge.read_memory(0x7E00A9), "quadrant_y": bridge.read_memory(0x7E00AA),
        "room_bounds": [word(a) for a in range(0x600, 0x610, 2)],
        "camera_bounds": [word(a) for a in range(0x618, 0x620, 2)],
    }


def _camera_settled_in(sample: dict[str, Any], room: int) -> bool:
    return (sample["module"] == 7 and sample["submodule"] == 0 and sample["indoors"] != 0
            and sample["room"] == room and sample["on_screen"])


def walk_dungeon_entrance(bridge, entrance: int, room: int, button: str, max_frames: int) -> dict[str, Any]:
    """Walk from a settled exterior. Let the cartridge select and load the entrance."""
    if (bridge.read_memory(WRAM["MOD"]) != 9 or bridge.read_memory(WRAM["SUB"]) != 0
            or bridge.read_memory(WRAM["INDOORS"]) != 0):
        raise ValueError("walk_dungeon_entrance must start outside at a settled overworld doorway")
    for _ in range(max_frames):
        _step_frames(bridge, 1, button)
        if bridge.read_memory(WRAM["MOD"]) != 9:
            break
    else:
        raise RuntimeError(f"Controller never left the exterior at entrance ${entrance:02X}")
    _wait_until(bridge, lambda: bridge.read_memory(WRAM["MOD"]) == 7
                and bridge.read_memory(WRAM["SUB"]) == 0, 720, 2, "walked dungeon entrance")
    sample = dungeon_camera_sample(bridge)
    if sample["entrance"] != entrance or not _camera_settled_in(sample, room):
        raise RuntimeError(f"Wrong entrance, room, or camera after walking inside: {sample}")
    return sample


def _warp_target(bridge, warp: dict[str, Any]) -> None:
    _pause_wait(bridge)
    kind = warp["kind"]

    if kind in ("overworld", "special_overworld"):
        area = int(warp["area"])
        parent = int(warp.get("parent", area))
        size = int(warp.get("size", 0))
        base_map = parent - 0x80 if parent >= 0x80 else (parent - 0x40 if parent >= 0x40 else parent)
        col, row = base_map % 8, base_map // 8
        ox, oy = col * 0x200, row * 0x200
        w = 0x400 if size in (1, 2) else 0x200
        h = 0x400 if size in (1, 3) else 0x200
        x = int(warp.get("x", ox + w // 2))
        y = int(warp.get("y", oy + h // 2))
        cam_x = int(warp.get("cam_x", max(ox, min(ox + w - 0x100, x - 0x78))))
        cam_y = int(warp.get("cam_y", max(oy, min(oy + h - 0x0E0, y - 0x68))))
        dx = (cam_x - ox) & 0x03F0
        dy = (cam_y - oy) & 0x03F0
        scroll_84 = (dy << 3) | (dx >> 3)

        words = [
            parent, 0x0016, cam_y, cam_x, y, x, area, scroll_84,
            y + 15, x + 7,
            oy, oy + h - 0x0E2, ox, ox + w - 0x100,
            (oy - 0xE0) & 0xFFFF, oy + h,
            (ox - 0x100) & 0xFFFF, ox + w,
            0x2000, 0x0A3F,
            0, 0, 0, 0, 0,
        ]
        for i, val in enumerate(words):
            bridge.write_memory16(0x7EC140 + i * 2, val)
        if kind == "overworld":
            # The seed save may sit in the Eon Abyss ($40). Left stale, Kalyxo interiors
            # entered from this warp load Abyss GBC wall art (looked like garbled $135/$113).
            bridge.write_memory(WRAM["SAVED_WORLD"], 0x40 if 0x40 <= parent < 0x80 else 0x00)
        bridge.write_memory16(0x7E0696, 0)
        bridge.write_memory16(0x7E0698, 0)
        bridge.write_memory(WRAM["INDOORS"], 1)
        bridge.write_memory16(WRAM["ROOM"], 0x0151)
        for addr in (WRAM["CONTINUE_FLAG"], WRAM["RESPAWN_FLAG"], 0x7E009B, WRAM["SUB"], 0x7E00B0):
            bridge.write_memory(addr, 0)
        bridge.write_memory(WRAM["BRIGHT"], 0x80)
        bridge.write_memory(WRAM["MOD"], 0x08)
        _wait_until(
            bridge,
            lambda: bridge.read_memory(WRAM["MOD"]) == 0x09
            and bridge.read_memory(WRAM["SUB"]) == 0
            and bridge.read_memory(WRAM["BRIGHT"]) == 0x0F,
            480,
            4,
            f"overworld warp ${area:02X}",
        )
        _step_frames(bridge, 8)
        return

    if kind == "overworld_via_room":
        via_room = int(warp["via_room"])
        bridge.write_memory16(WRAM["ROOM"], via_room)
        bridge.write_memory(WRAM["INDOORS"], 1)
        for addr in (WRAM["CONTINUE_FLAG"], WRAM["RESPAWN_FLAG"], 0x7E009B, WRAM["SUB"], 0x7E00B0):
            bridge.write_memory(addr, 0)
        bridge.write_memory(WRAM["BRIGHT"], 0x80)
        bridge.write_memory(WRAM["MOD"], 0x08)
        _wait_until(
            bridge,
            lambda: bridge.read_memory(WRAM["MOD"]) in (0x09, 0x0B)
            and bridge.read_memory(WRAM["SUB"]) == 0
            and bridge.read_memory(WRAM["BRIGHT"]) == 0x0F,
            600,
            4,
            f"overworld exit via room ${via_room:03X}",
        )
        _step_frames(bridge, 8)
        return

    # Dungeon warps
    if "water_state" in warp:
        bridge.write_memory(WRAM["WATER_STATE"], int(warp["water_state"]) & 0xFF)
    if "minecart_track" in warp:
        tr = int(warp["minecart_track"]) & 0x1F
        if "minecart_room" in warp:
            bridge.write_memory16(WRAM["MINECART_TRACK_ROOM"] + tr * 2, int(warp["minecart_room"]) & 0xFFFF)
        if "minecart_x" in warp:
            bridge.write_memory16(WRAM["MINECART_TRACK_X"] + tr * 2, int(warp["minecart_x"]) & 0xFFFF)
        if "minecart_y" in warp:
            bridge.write_memory16(WRAM["MINECART_TRACK_Y"] + tr * 2, int(warp["minecart_y"]) & 0xFFFF)

    room_id = int(warp["room_id"])
    if kind == "dungeon_entrance":
        entrance = int(warp["entrance"])
        bridge.write_memory16(WRAM["ENTRANCE"], entrance & 0xFF)
        bridge.write_memory(WRAM["CONTINUE_FLAG"], 1)
        bridge.write_memory(WRAM["RESPAWN_FLAG"], 0)
        bridge.write_memory(WRAM["INDOORS"], 1)
        bridge.write_memory(WRAM["SUB"], 0)
        bridge.write_memory(0x7E00B0, 0)
        bridge.write_memory(WRAM["MOD"], 0x05)
        _wait_until(
            bridge,
            lambda: bridge.read_memory(WRAM["MOD"]) == 0x07
            and bridge.read_memory(WRAM["SUB"]) == 0
            and bridge.read_memory16(WRAM["ROOM"]) == room_id,
            720,
            4,
            f"dungeon entrance ${entrance:02X} -> room ${room_id:03X}",
        )
    elif kind == "chute_drop":
        prev_room = int(warp["prev_room_id"])
        bridge.write_memory16(WRAM["PREV_ROOM"], prev_room)
        bridge.write_memory16(WRAM["ROOM"], room_id)
        bridge.write_memory(WRAM["INDOORS"], 1)
        bridge.write_memory(0x7E00B0, 0)
        if "x" in warp:
            bridge.write_memory16(WRAM["LINK_X"], int(warp["x"]))
        if "y" in warp:
            bridge.write_memory16(WRAM["LINK_Y"], int(warp["y"]))
        bridge.write_memory(WRAM["SUB"], 0x07)  # indoor fall/chute submodule
        _wait_until(
            bridge,
            lambda: bridge.read_memory(WRAM["MOD"]) == 0x07
            and bridge.read_memory(WRAM["SUB"]) == 0
            and bridge.read_memory16(WRAM["ROOM"]) == room_id,
            720,
            4,
            f"chute drop ${prev_room:03X} -> ${room_id:03X}",
        )
    else:  # dungeon_room direct reload
        bridge.write_memory16(WRAM["PREV_ROOM"], bridge.read_memory16(WRAM["ROOM"]))
        bridge.write_memory16(WRAM["ROOM"], room_id)
        bridge.write_memory(WRAM["INDOORS"], 1)
        bridge.write_memory(0x7E00B0, 0)
        bridge.write_memory(WRAM["SUB"], 0x0F)
        _wait_until(
            bridge,
            lambda: bridge.read_memory(WRAM["MOD"]) == 0x07
            and bridge.read_memory(WRAM["SUB"]) == 0
            and bridge.read_memory16(WRAM["ROOM"]) == room_id,
            720,
            4,
            f"dungeon room ${room_id:03X}",
        )

    bx, by = (room_id & 0x0F) * 512, (room_id >> 4) * 512
    if "floor" in warp:
        bridge.write_memory(WRAM["FLOOR"], int(warp["floor"]) & 0xFF)
    if "plane" in warp:
        bridge.write_memory(WRAM["LAYER"], int(warp["plane"]) & 0xFF)
    if "lx" in warp:
        bridge.write_memory16(WRAM["LINK_X"], bx + int(warp["lx"]))
    elif "x" in warp and kind != "chute_drop":
        bridge.write_memory16(WRAM["LINK_X"], int(warp["x"]))
    if "ly" in warp:
        bridge.write_memory16(WRAM["LINK_Y"], by + int(warp["ly"]))
    elif "y" in warp and kind != "chute_drop":
        bridge.write_memory16(WRAM["LINK_Y"], int(warp["y"]))
    _step_frames(bridge, 8)


def _format_subtitle(mode: str, state: dict[str, Any]) -> str:
    if mode == "overworld":
        return f"area=${state['area']:02X} ({state['link_x']:04X},{state['link_y']:04X}) mod={state['module']}"
    extra = f" fl={state['floor']} pl={state['layer']}"
    if state.get("mounted"):
        extra += " mnt=1"
    return f"rm=${state['room_id']:03X} ({state['lx']},{state['ly']}){extra}"


def _ns_progress(step: str) -> None:
    if not os.environ.get("OOS_NATIVE_SESSION_REGISTRY"):
        return
    subprocess.run(
        [sys.executable, str(NATIVE_SESSION), "progress", "--step", step[:200]],
        check=False,
    )


def _ns_bookmark(name: str, provenance: str, rom: Path) -> str | None:
    if not os.environ.get("OOS_NATIVE_SESSION_REGISTRY"):
        return None
    proc = subprocess.run(
        [
            sys.executable,
            str(NATIVE_SESSION),
            "bookmark",
            name[:120],
            "--provenance",
            provenance,
            "--rom",
            str(rom),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def _boot_to_gameplay(bridge) -> int | None:
    _step_frames(bridge, 1)
    _wait_until(
        bridge,
        lambda: (bridge.read_memory(WRAM["MOD"]), bridge.read_memory(WRAM["SUB"])) == (0, 8)
        or bridge.read_memory(WRAM["MOD"]) in (1, 7, 9),
        2700,
        16,
        "title",
    )
    if bridge.read_memory(WRAM["MOD"]) == 0:
        _tap(bridge, "Start", 4, 12)
    _wait_until(
        bridge,
        lambda: (bridge.read_memory(WRAM["MOD"]), bridge.read_memory(WRAM["SUB"])) == (1, 5)
        or bridge.read_memory(WRAM["MOD"]) in (7, 9),
        400,
        8,
        "file select",
    )
    selected_file = None
    if (bridge.read_memory(WRAM["MOD"]), bridge.read_memory(WRAM["SUB"])) == (1, 5):
        # Module01_FileSelect ($0C:CF72) indexes the save slot with $C8.
        selected_file = bridge.read_memory(0x7E00C8) + 1
        _tap(bridge, "Start", 4, 16)
    _wait_until(
        bridge,
        lambda: bridge.read_memory(WRAM["MOD"]) in (7, 9) and bridge.read_memory(WRAM["SUB"]) == 0,
        1800,
        16,
        "gameplay",
    )
    return selected_file


def _restrict_provenance(inherited: str, *constraints: str | None) -> str:
    # A scenario may identify assistance but can never vouch for its seed.
    labels = (inherited, *constraints)
    for label in ("warp", "fixture", "unknown"):
        if label in labels:
            return label
    return "natural"


def _producer_provenance(target: dict, phase: str, rom_sha256: str) -> str:
    route = target["route"]
    if route["schema"] != "oos.replay_route.v1":
        return "unknown"
    seed = route["seed"]
    operations = route["operations"]
    setup_count = route["setup_operations"]
    if (type(setup_count) is not int or not 0 <= setup_count <= len(operations)
            or phase not in ("start", "end") or seed["provenance"] not in VALID_PROVENANCES):
        return "unknown"
    provenance = seed["provenance"]
    if seed["rom_sha256"] != rom_sha256 or not re.fullmatch(r"[0-9a-f]{64}", seed["bookmark_sha256"] or ""):
        provenance = _restrict_provenance(provenance, "unknown")
    if seed.get("state_sha256"):
        # The producer admitted this MSS against its own bound producer receipt.
        if (not re.fullmatch(r"[0-9a-f]{64}", seed.get("parent_receipt_sha256") or "")
                or setup_count < 1 or operations[0].get("kind") != "restore"
                or any(operations[0].get(k) != seed.get(k) for k in
                       ("rom_sha256", "state_sha256", "bookmark_sha256", "provenance"))):
            provenance = _restrict_provenance(provenance, "unknown")
    elif (not re.fullmatch(r"[0-9a-f]{64}", seed.get("sram_sha256") or "")
          or route.get("selected_file") not in (1, 2, 3) or route.get("selected_file") != seed.get("file")):
        provenance = _restrict_provenance(provenance, "unknown")
    labels = [route["start_provenance"]]
    if phase == "end":
        labels.append(route["end_provenance"])
    if any(label not in VALID_PROVENANCES for label in labels):
        return "unknown"
    for i, op in enumerate(operations if phase == "end" else operations[:setup_count]):
        kind = op["kind"]
        if kind == "warp":
            labels.append("warp")
        elif kind == "write":
            labels.append("fixture")
        elif kind == "restore":
            if i or not seed.get("state_sha256"):
                labels.append("unknown")
        elif kind not in VALID_STEP_KINDS:
            labels.append("unknown")
    return _restrict_provenance(provenance, *labels)


def _checkpoint_origin(report_path: Path, manifest_sha256: str, state_sha256: str, rom_sha256: str):
    if not report_path.is_file():
        return "unknown", None
    encoded = report_path.read_bytes()
    report = json.loads(encoded)
    if report.get("schema") != SCHEMA_REPORT:
        return "unknown", None
    matches = [(target, bm) for target in report.get("targets", []) if target.get("rom_sha256") == rom_sha256
               for bm in target.get("bookmarks", []) if bm.get("manifest_sha256") == manifest_sha256
               and bm.get("state_sha256") == state_sha256]
    if len(matches) != 1:
        return "unknown", None
    target, bm = matches[0]
    try:
        provenance = _producer_provenance(target, bm["phase"], rom_sha256)
    except (KeyError, TypeError, AttributeError):
        return "unknown", None
    return provenance, hashlib.sha256(encoded).hexdigest()


def _bookmark_record(manifest_path: str, phase: str) -> dict:
    data = Path(manifest_path).read_bytes()
    manifest = json.loads(data)
    return {"phase": phase, "manifest": manifest_path, "manifest_sha256": hashlib.sha256(data).hexdigest(),
            "state_sha256": manifest["state"]["sha256"]}


def _checkpoint_seed(manifest: Path, rom_sha256: str, home: Path, receipt: str | None) -> tuple[Path, dict]:
    raw = manifest.read_bytes()
    bookmark = json.loads(raw)
    if (bookmark.get("schema") != "oracle.playtest-bookmark.v1"
            or (bookmark.get("state") or {}).get("format") != "Mesen2 MSS"):
        raise ValueError(f"{manifest}: expected an oracle.playtest-bookmark.v1 Mesen2 MSS")
    if (bookmark.get("rom") or {}).get("sha256") != rom_sha256:
        raise ValueError(f"{manifest}: checkpoint does not match target ROM {rom_sha256}")
    state = bookmark["state"]
    if not isinstance(state.get("path"), str) or not state["path"]:
        raise ValueError(f"{manifest}: checkpoint has no state path")
    source = manifest.parent / state["path"]
    blob = source.read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    if not blob or digest != state.get("sha256"):
        raise ValueError(f"{source}: checkpoint state bytes do not match bookmark")
    # Stage exactly the bytes that were verified for the target.
    staged = home / "input.mss"
    staged.write_bytes(blob)
    manifest_sha256 = hashlib.sha256(raw).hexdigest()
    declared = bookmark.get("provenance")
    if declared not in VALID_PROVENANCES:
        declared = "unknown"
    report_path = Path(receipt) if receipt else manifest.parent.parent.parent / "paired_replay.json"
    origin, parent_hash = _checkpoint_origin(report_path, manifest_sha256, digest, rom_sha256)
    provenance = _restrict_provenance(declared, origin)
    return staged, {"bookmark": str(manifest), "bookmark_sha256": manifest_sha256,
                    "parent_receipt": str(report_path) if parent_hash else None,
                    "parent_receipt_sha256": parent_hash, "state_sha256": digest,
                    "sram_sha256": None, "rom_sha256": rom_sha256, "provenance": provenance}


def _run_single_target(
    *,
    label: str,
    rom_path: Path,
    scenario: dict[str, Any],
    out_dir: Path,
    srm_seed: Path,
    seed_audit: dict | None = None,
) -> dict[str, Any]:
    MesenBridge = _import_mesen_bridge()
    slug = slugify(label)
    inst_base = os.environ.get("OOS_NATIVE_SESSION_INSTANCE") or f"paired-{os.getpid()}"
    instance = f"{inst_base}-{slug}"
    homes = out_dir / "homes"
    homes.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix=f"{slug}-", dir=homes))
    (home / "Saves").mkdir()
    rom_bytes = rom_path.read_bytes()
    expected_sha1 = hashlib.sha1(rom_bytes).hexdigest()
    rom_sha256 = hashlib.sha256(rom_bytes).hexdigest()
    checkpoint_path = None
    setup = scenario["setup"]
    if setup["checkpoint"]:
        checkpoint_path, seed = _checkpoint_seed(
            Path(setup["checkpoint"]).expanduser().resolve(), rom_sha256, home, setup["checkpoint_receipt"])
    else:
        sram_sha256 = None
        if srm_seed.is_file():
            battery = srm_seed.read_bytes()
            sram_sha256 = hashlib.sha256(battery).hexdigest()
            (home / "Saves" / f"{rom_path.stem}.srm").write_bytes(battery)
        elif srm_seed != DEFAULT_SRM_SEED or seed_audit:
            raise ValueError(f"Seed SRM not found: {srm_seed}")
        seed = {"bookmark": None, "bookmark_sha256": None, "rom_sha256": None,
                "state_sha256": None, "sram_sha256": sram_sha256, "provenance": "unknown"}
        if seed_audit:
            if sram_sha256 != seed_audit["sram_sha256"]:
                raise ValueError("Seed SRM changed since the stop audit")
            if seed_audit.get("bookmark"):
                seed.update(seed_audit["ancestry"])
                if seed["rom_sha256"] != rom_sha256:
                    seed["provenance"] = _restrict_provenance(seed["provenance"], "fixture")
    provenance = _restrict_provenance(seed["provenance"], setup["provenance"])
    route = {"schema": "oos.replay_route.v1", "seed": seed, "operations": []}
    sock = Path("/tmp") / f"mesen2-{instance}.sock"

    subprocess.run(
        [
            "bash",
            str(MESEN_LAUNCHER),
            "--headless",
            "--no-register",
            "--instance",
            instance,
            "--home",
            str(home),
            "--socket",
            str(sock),
            "--rom",
            str(rom_path),
        ],
        cwd=REPO_ROOT,
        check=True,
    )
    os.environ["MESEN2_SOCKET_PATH"] = str(sock)
    bridge = MesenBridge(str(sock), auto_reconnect=False, max_retries=0)
    if not bridge.ensure_connected(retries=20, delay=0.4):
        raise RuntimeError(f"Could not connect to Mesen2 socket {sock}")

    for _ in range(80):
        actual = str(bridge.get_rom_info().get("sha1", "")).lower()
        if actual == expected_sha1:
            break
        if actual and actual != "0" * 40:
            raise RuntimeError(f"Unexpected cartridge sha1 {actual}, expected {expected_sha1}")
        time.sleep(0.1)
    else:
        raise RuntimeError("Timed out verifying cartridge SHA-1 identity")

    _pause_wait(bridge)
    for _ in range(50):
        if bridge.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"}).get("success") and bridge.get_cpu_state():
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("Mesen debugger input unavailable")

    if checkpoint_path:
        import savestate_guard as _sg
        _sg.require_matching_savestate(
            checkpoint_path,
            rom_path=rom_path,
            rom_sha1=expected_sha1,
            metadata=seed,
        )
        if not bridge.load_state(path=str(checkpoint_path), allow_external=True):
            raise RuntimeError(f"Mesen rejected checkpoint {checkpoint_path}")
        _pause_wait(bridge)
    else:
        _ns_progress(f"[{label}] Booting {rom_path.name} to gameplay")
        selected_file = _boot_to_gameplay(bridge)
        route["selected_file"] = selected_file
        if selected_file != seed.get("file") or selected_file is None:
            provenance = _restrict_provenance(provenance, "unknown")

    extra_addrs = _collect_referenced_addrs(scenario)

    def observe():
        return sample_state(bridge, scenario, extra_addrs=extra_addrs)

    current = observe()
    if checkpoint_path:
        route["operations"].append({"kind": "restore", "provenance": seed["provenance"],
                                    "state_sha256": seed["state_sha256"], "rom_sha256": rom_sha256,
                                    "bookmark_sha256": seed["bookmark_sha256"], "after": current})
    for w_entry in setup["writes"]:
        _apply_write(bridge, w_entry)
        after = observe()
        route["operations"].append({"kind": "write", **w_entry, "before": current, "after": after})
        current = after
        provenance = _restrict_provenance(provenance, "fixture")
    if setup.get("warp") is not None:
        _warp_target(bridge, setup["warp"])
        after = observe()
        route["operations"].append({"kind": "warp", "warp": setup["warp"], "before": current, "after": after})
        current = after
        provenance = "warp"

    initial = current
    route["start_provenance"] = provenance
    route["setup_operations"] = len(route["operations"])
    _ns_progress(f"[{label}] Setup complete; running {len(scenario['input_steps'])} input step(s)")
    bookmarks: list[dict[str, str]] = []
    start_bm = _ns_bookmark(f"{label}: {setup['bookmark_label']}", provenance, rom_path)
    if start_bm:
        bookmarks.append(_bookmark_record(start_bm, "start"))

    start_png = out_dir / f"{slug}-start.png"
    start_png.write_bytes(bridge.screenshot())

    phases: dict[str, dict[str, Any]] = {}
    step_checks: list[dict[str, Any]] = []
    for idx, step in enumerate(scenario["input_steps"]):
        kind = step["kind"]
        step_label = step.get("label") or f"step-{idx}"
        if kind == "hold":
            remaining = int(step["frames"])
            chunk = int(step["step"])
            while remaining > 0:
                if step.get("stop_when") is not None:
                    cur_s = sample_state(bridge, scenario, extra_addrs=extra_addrs)
                    ok, _ = evaluate_predicate(
                        step["stop_when"],
                        {"initial": initial, "final": cur_s, "phases": phases},
                    )
                    if ok:
                        break
                take = min(chunk, remaining)
                _step_frames(bridge, take, step["button"])
                remaining -= take
        elif kind == "tap":
            _tap(bridge, step["button"], hold=int(step["hold"]), settle=int(step["settle"]))
        elif kind == "wait_until":
            _wait_until(
                bridge,
                lambda: evaluate_predicate(
                    step["predicate"],
                    {
                        "initial": initial,
                        "final": sample_state(bridge, scenario, extra_addrs=extra_addrs),
                        "phases": phases,
                    },
                )[0],
                int(step["max_frames"]),
                int(step["step"]),
                step_label,
            )
        elif kind == "write":
            _apply_write(bridge, step)
            provenance = _restrict_provenance(provenance, "fixture")
        elif kind == "warp":
            _warp_target(bridge, step["warp"])
            provenance = "warp"
        elif kind == "snapshot":
            snap_png = out_dir / f"{slug}-{slugify(step_label)}.png"
            snap_png.write_bytes(bridge.screenshot())
        elif kind == "walk_dungeon_entrance":
            sample = walk_dungeon_entrance(bridge, step["entrance"], step["room"],
                                           step["button"], step["max_frames"])
            step_checks.append({"label": step_label, "kind": kind, "passed": True, "camera": sample})
        elif kind == "check_dungeon_camera":
            sample = dungeon_camera_sample(bridge)
            step_checks.append({"label": step_label, "kind": kind,
                                "passed": _camera_settled_in(sample, step["room"]), "camera": sample})
        elif kind == "check_minecart":
            cur_s = sample_state(bridge, scenario, extra_addrs=extra_addrs)
            mc = cur_s.get("minecart") or {}
            ok = True
            if "expect_mounted" in step:
                ok = ok and (bool(mc.get("mounted")) == bool(step["expect_mounted"]))
            if "expect_cart_present" in step:
                ok = ok and ((mc.get("cart_count", 0) > 0) == bool(step["expect_cart_present"]))
            if "expect_room" in step:
                ok = ok and (mc.get("track_room") == step["expect_room"])
            step_checks.append({"label": step_label, "kind": kind, "passed": ok, "minecart": mc})
        elif kind == "check_chute":
            cur_s = sample_state(bridge, scenario, extra_addrs=extra_addrs)
            ok = cur_s["room_id"] == step["expect_room"]
            if "expect_floor" in step:
                ok = ok and (cur_s["floor"] == step["expect_floor"])
            if "expect_plane" in step:
                ok = ok and (cur_s["layer"] == step["expect_plane"])
            step_checks.append({"label": step_label, "kind": kind, "passed": ok, "room_id": cur_s["room_id"]})
        elif kind == "check_water":
            cur_s = sample_state(bridge, scenario, extra_addrs=extra_addrs)
            actual_ws = cur_s["water_state"] & int(step["mask"]) if "mask" in step else cur_s["water_state"]
            ok = actual_ws == step["expect_water_state"]
            step_checks.append({"label": step_label, "kind": kind, "passed": ok, "water_state": actual_ws})
        elif kind == "check_wram":
            cur_s = sample_state(bridge, scenario, extra_addrs=extra_addrs)
            res = evaluate_assertion(step["check"], {"initial": initial, "final": cur_s, "phases": phases})
            step_checks.append({"label": step_label, "kind": kind, **res})

        after = observe()
        route["operations"].append({**step, "label": step_label, "before": current, "after": after,
                                    "frames": after["frame"] - current["frame"]})
        current = after
        if step.get("label"):
            phases[step["label"]] = current

    final = current
    end_png = out_dir / f"{slug}-end.png"
    end_png.write_bytes(bridge.screenshot())
    route["end_provenance"] = provenance
    end_bm = _ns_bookmark(f"{label}: {scenario['title']} outcome", provenance, rom_path)
    if end_bm:
        bookmarks.append(_bookmark_record(end_bm, "end"))

    # Gracefully stop this Mesen instance before launching the next target.
    try:
        bridge.send_command("QUIT")
    except Exception:
        pass

    context = {"initial": initial, "final": final, "phases": phases}
    assertions = evaluate_assertions(scenario["wram_assertions"], context)
    context["assertions"] = assertions
    pred_ok, pred_trace = evaluate_predicate(scenario["pass_predicate"], context)
    all_step_checks_ok = all(bool(sc.get("passed")) for sc in step_checks)
    passed = bool(pred_ok and all_step_checks_ok)

    dungeon_items = {}
    if scenario["mode"] == "dungeon":
        from campaign_progression import read_d4_pot_item
        dungeon_items["d4_pot_item"] = read_d4_pot_item(rom_bytes)
        dungeon_items["d4_warden_pot_item"] = read_d4_pot_item(rom_bytes, room=0x46)

    return {
        **dungeon_items,
        "label": label,
        "slug": slug,
        "rom_path": str(rom_path),
        "rom_sha256": rom_sha256,
        "passed": passed,
        "initial": initial,
        "final": final,
        "phases": phases,
        "assertions": assertions,
        "step_checks": step_checks,
        "predicate_trace": pred_trace,
        "bookmarks": bookmarks,
        "route": route,
        "start_png": str(start_png),
        "end_png": str(end_png),
        "start_subtitle": _format_subtitle(scenario["mode"], initial),
        "end_subtitle": _format_subtitle(scenario["mode"], final),
    }


def _import_save_audit():
    """Lazily import Scripts/QA/save_audit.py for earned-save validation."""
    qa_dir = str(REPO_ROOT / "Scripts" / "QA")
    if qa_dir not in sys.path:
        sys.path.insert(0, qa_dir)
    import save_audit  # type: ignore

    return save_audit


def resolve_and_audit_seed(
    *,
    scenario: dict[str, Any],
    landed_rom: Path,
    cli_srm_seed: Path | None = None,
    cli_stop: str | None = None,
    cli_stop_bookmark: Path | None = None,
    audit_atlas: Path | None = None,
) -> tuple[Path, dict[str, Any] | None]:
    """Resolve the effective seed SRM and optionally enforce save_audit stop checks."""
    raw_bm = cli_stop_bookmark or scenario.get("stop_bookmark")
    bookmark_path = Path(raw_bm).expanduser().resolve() if raw_bm else None
    stop_id = str(cli_stop or scenario.get("stop") or "").strip() or None
    cli_seed_resolved = Path(cli_srm_seed).expanduser().resolve() if cli_srm_seed else None

    if cli_seed_resolved is not None:
        srm_seed = cli_seed_resolved
    elif scenario.get("srm_seed"):
        srm_seed = Path(scenario["srm_seed"]).expanduser().resolve()
    else:
        srm_seed = DEFAULT_SRM_SEED

    if scenario["setup"].get("checkpoint") and (cli_seed_resolved or bookmark_path or stop_id):
        raise ValueError("A checkpoint restore cannot also use a battery seed or stop")
    if bookmark_path is None and stop_id is None:
        return srm_seed, None

    save_audit = _import_save_audit()
    ancestry = None
    if bookmark_path is not None:
        if not bookmark_path.is_file():
            raise ValueError(f"Stop bookmark not found: {bookmark_path}")
        manifest_raw = bookmark_path.read_bytes()
        manifest = json.loads(manifest_raw)
        rom_sha = sha256_file(landed_rom)
        bm_srm, bm_stop = save_audit.battery_from_bookmark(bookmark_path, rom_sha)
        if manifest_raw != bookmark_path.read_bytes():
            raise ValueError("Seed bookmark changed during validation")
        if cli_seed_resolved and sha256_file(cli_seed_resolved) != manifest["cartridge_sram"]["sha256"]:
            raise ValueError("Explicit SRM does not match the stop bookmark")
        file_no = manifest["cartridge_sram"].get("file", 1)
        if type(file_no) is not int or file_no not in (1, 2, 3):
            raise ValueError("Seed bookmark names an invalid battery file slot")
        provenance = manifest.get("provenance")
        ancestry = {"bookmark": str(bookmark_path), "bookmark_sha256": hashlib.sha256(manifest_raw).hexdigest(),
                    "rom_sha256": rom_sha, "file": file_no,
                    "provenance": provenance if provenance in VALID_PROVENANCES else "unknown"}
        if cli_seed_resolved is None:
            srm_seed = bm_srm.expanduser().resolve()
        if stop_id is None:
            stop_id = bm_stop

    assert stop_id is not None
    if not srm_seed.is_file():
        raise ValueError(f"Seed SRM not found for stop audit ({stop_id}): {srm_seed}")

    atlas_path = Path(audit_atlas).expanduser().resolve() if audit_atlas else save_audit.DEFAULT_ATLAS
    sram_sha256 = sha256_file(srm_seed)
    if ancestry and sram_sha256 != manifest["cartridge_sram"]["sha256"]:
        raise ValueError("Seed SRM changed since bookmark validation")
    report = save_audit.check_battery(srm_seed, stop_id, atlas=atlas_path,
                                      file_no=ancestry["file"] if ancestry else 1)
    if sram_sha256 != sha256_file(srm_seed):
        raise ValueError("Seed SRM changed during the stop audit")
    report["sram_sha256"] = sram_sha256
    report["ancestry"] = ancestry
    if not report.get("ok"):
        summary = "; ".join(
            f"{err.get('field')} {err.get('addr')} ({err.get('why')})"
            for err in report.get("errors", [])[:3]
        ) or "save_audit errors present"
        raise ValueError(f"Seed SRM failed save_audit for stop {stop_id}: {summary}")

    report["bookmark"] = str(bookmark_path) if bookmark_path is not None else None
    return srm_seed, report


def _execute_worker(
    *,
    landed_rom: Path,
    candidates: list[tuple[str, Path]],
    scenario_path: Path,
    out_dir: Path,
    cli_srm_seed: Path | None = None,
    cli_stop: str | None = None,
    cli_stop_bookmark: Path | None = None,
    audit_atlas: Path | None = None,
) -> int:
    scenario = load_scenario(scenario_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    srm_seed, seed_audit = resolve_and_audit_seed(
        scenario=scenario,
        landed_rom=landed_rom,
        cli_srm_seed=cli_srm_seed,
        cli_stop=cli_stop,
        cli_stop_bookmark=cli_stop_bookmark,
        audit_atlas=audit_atlas,
    )

    targets: list[tuple[str, Path]] = [("landed", landed_rom), *candidates]
    results: list[dict[str, Any]] = []
    for label, rom_path in targets:
        results.append(
            _run_single_target(
                label=label,
                rom_path=rom_path,
                scenario=scenario,
                out_dir=out_dir,
                srm_seed=srm_seed,
                seed_audit=seed_audit,
            )
        )

    strip_path = out_dir / "paired_comparison.png"
    strip_info = compose_comparison_strip(
        results,
        strip_path,
        title=scenario["title"],
        mode=scenario["mode"],
    )

    candidate_results = results[1:]
    overall_ok = all(r["passed"] for r in candidate_results) if candidate_results else results[0]["passed"]
    report = {
        "schema": SCHEMA_REPORT,
        "created_at": utc_now_iso(),
        "session_id": os.environ.get("OOS_NATIVE_SESSION_RECORD_ID")
        or os.environ.get("OOS_NATIVE_SESSION_INSTANCE"),
        "scenario_path": str(scenario_path),
        "title": scenario["title"],
        "mode": scenario["mode"],
        "srm_seed": str(srm_seed),
        "eligible_for_campaign_proof": False,
        "seed_audit": seed_audit,
        "ok": overall_ok,
        "comparison_strip": strip_info,
        "targets": results,
    }
    report_path = out_dir / "paired_replay.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if overall_ok else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--landed-rom", type=Path, required=False, help="Landed baseline playable ROM (.sfc)")
    ap.add_argument(
        "--candidate",
        action="append",
        default=[],
        metavar="LABEL=PATH",
        help="Repeatable candidate ROM specification (e.g. --candidate alt_a=/path/to/a.sfc)",
    )
    ap.add_argument("--scenario", type=Path, required=True, help="Path to scenario JSON spec")
    ap.add_argument("--out-dir", type=Path, required=False, help="Output directory for receipts and comparison PNG")
    ap.add_argument("--srm-seed", type=Path, default=None, help="Explicit .srm seed override")
    ap.add_argument(
        "--stop",
        default=None,
        help="Oracle stop ID (D1..D8, S1..S3, FORT) to audit seed SRM via save_audit.py",
    )
    ap.add_argument(
        "--stop-bookmark",
        type=Path,
        default=None,
        help="oracle.playtest-bookmark.v1 JSON bookmark from stop_saves.py",
    )
    ap.add_argument(
        "--audit-atlas",
        type=Path,
        default=None,
        help="Optional atlas.json override for save_audit.py",
    )
    ap.add_argument("--owner", default="paired-replay", help="Native session owner name")
    ap.add_argument("--deadline", type=int, default=None, help="Session deadline seconds (overrides scenario deadline)")
    ap.add_argument("--wait", type=int, default=600, help="Seconds to wait in line for the mesen lane")
    ap.add_argument("--max-run", type=float, default=None,
                    help="Raise the 900 s mesen run cap (native_session.py --max-run; logged)")
    ap.add_argument("--validate-only", action="store_true", help="Validate scenario JSON and exit without launching Mesen")
    ap.add_argument("--json", action="store_true", help="Emit JSON summary to stdout")
    ap.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    ap.add_argument("--fixture-diagnostic", action="store_true",
                    help="Run a scoped seeded scenario. Use campaign_replay.py for fresh controller-route proof.")
    args = ap.parse_args(argv)
    if not args.validate_only and not args.fixture_diagnostic:
        ap.error("Paired scenarios use prepared starts. Use campaign_replay.py for new agent route qualification.")

    scenario_path = args.scenario.expanduser().resolve()
    try:
        scenario = load_scenario(scenario_path)
    except (OSError, json.JSONDecodeError, ScenarioValidationError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"[PairedReplay] Invalid scenario: {exc}", file=sys.stderr)
        return 2

    if args.validate_only:
        summary = {
            "ok": True,
            "schema": scenario["schema"],
            "title": scenario["title"],
            "mode": scenario["mode"],
            "stop": scenario.get("stop"),
            "input_steps": len(scenario["input_steps"]),
            "wram_assertions": len(scenario["wram_assertions"]),
        }
        print(json.dumps(summary, indent=2))
        return 0

    if not args.landed_rom or not args.out_dir:
        ap.error("--landed-rom and --out-dir are required unless --validate-only is set")

    landed_rom = args.landed_rom.expanduser().resolve()
    if not landed_rom.is_file():
        print(f"[PairedReplay] Landed ROM not found: {landed_rom}", file=sys.stderr)
        return 2

    candidates: list[tuple[str, Path]] = []
    for raw_c in args.candidate:
        try:
            label, cpath = parse_candidate_spec(raw_c)
        except ValueError as exc:
            print(f"[PairedReplay] {exc}", file=sys.stderr)
            return 2
        if not cpath.is_file():
            print(f"[PairedReplay] Candidate ROM '{label}' not found: {cpath}", file=sys.stderr)
            return 2
        candidates.append((label, cpath))

    try:
        resolve_and_audit_seed(
            scenario=scenario,
            landed_rom=landed_rom,
            cli_srm_seed=args.srm_seed,
            cli_stop=args.stop,
            cli_stop_bookmark=args.stop_bookmark,
            audit_atlas=args.audit_atlas,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"[PairedReplay] {exc}", file=sys.stderr)
        return 2

    out_dir = args.out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Inside worker OR already inside an owning native_session run: execute directly
    if args._worker or os.environ.get("OOS_NATIVE_SESSION_REGISTRY"):
        rc = _execute_worker(
            landed_rom=landed_rom,
            candidates=candidates,
            scenario_path=scenario_path,
            out_dir=out_dir,
            cli_srm_seed=args.srm_seed,
            cli_stop=args.stop,
            cli_stop_bookmark=args.stop_bookmark,
            audit_atlas=args.audit_atlas,
        )
        if args.json and (out_dir / "paired_replay.json").is_file():
            print((out_dir / "paired_replay.json").read_text(encoding="utf-8").strip())
        return rc

    # Outer invocation: wrap automatically in Scripts/Agents/native_session.py run --lane mesen
    deadline = args.deadline if args.deadline is not None else int(scenario["deadline"])
    worker_cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--_worker",
        "--fixture-diagnostic",
        "--landed-rom",
        str(landed_rom),
        "--scenario",
        str(scenario_path),
        "--out-dir",
        str(out_dir),
        "--owner",
        args.owner,
    ]
    if args.srm_seed:
        worker_cmd.extend(["--srm-seed", str(args.srm_seed.expanduser().resolve())])
    if args.stop:
        worker_cmd.extend(["--stop", str(args.stop)])
    if args.stop_bookmark:
        worker_cmd.extend(["--stop-bookmark", str(args.stop_bookmark.expanduser().resolve())])
    if args.audit_atlas:
        worker_cmd.extend(["--audit-atlas", str(args.audit_atlas.expanduser().resolve())])
    for label, cpath in candidates:
        worker_cmd.extend(["--candidate", f"{label}={cpath}"])

    ns_cmd = [
        sys.executable,
        str(NATIVE_SESSION),
        "run",
        "--lane",
        "mesen",
        "--owner",
        args.owner,
        "--purpose",
        f"Paired replay: {scenario['title']}",
        "--run-dir",
        str(out_dir),
        "--deadline",
        str(deadline),
        "--wait",
        str(args.wait),
        *(["--max-run", str(args.max_run)] if args.max_run else []),
        "--",
        *worker_cmd,
    ]
    proc = subprocess.run(ns_cmd, cwd=REPO_ROOT)
    if args.json and (out_dir / "paired_replay.json").is_file():
        print((out_dir / "paired_replay.json").read_text(encoding="utf-8").strip())
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
