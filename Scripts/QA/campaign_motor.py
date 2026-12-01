"""Bounded informed controller movement for Oracle campaign waypoints.

The policy observes the actual emulator before each decision. It issues no
inputs itself and never edits, loads or restores the playing runtime.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import os
import sys
from typing import Any

from lakesnes_gauntlet import (
    PLAYABLE_MODULES,
    SRAM_CUR_HP,
    SRAM_MAX_HP,
    WRAM_AREA,
    WRAM_BRIGHT,
    WRAM_INDOORS,
    WRAM_LINK_DIR,
    WRAM_LINK_X,
    WRAM_LINK_Y,
    WRAM_MESSAGE,
    WRAM_MODULE,
    WRAM_MSG_SUB,
    WRAM_ROOM,
    WRAM_SUB,
    WRAM_SUBSCREEN_AREA,
)

AGENTS_DIR = Path(__file__).resolve().parents[1] / "Agents"
if str(AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(AGENTS_DIR))

from native_evidence import PROVENANCE, combine_provenance, provenance_record, tag_run_provenance

try:
    import walk_progress as _walk_progress_mod
except ImportError:
    _walk_progress_mod = None

WRAM_LAYER = 0x7E00EE
WRAM_OW_Y_OFF = 0x7E0708
WRAM_OW_Y_MASK = 0x7E070A
WRAM_OW_X_OFF = 0x7E070C
WRAM_OW_X_MASK = 0x7E070E

# Overworld entrance table PC offsets (LoROM $1B:B96F / $1B:BA71 / $1B:BB73)
OW_ENTRANCE_SCREENS_PC = 0x0DB96F
OW_ENTRANCE_TILES_PC = 0x0DBA71
OW_ENTRANCE_IDS_PC = 0x0DBB73
OW_ENTRANCE_BASE_COUNT = 129

# OOSX v1 overflow entrance tables ($5E:8000 / $5E:8100 / $5E:8200)
OOSX_META_PC = 0x342000
OOSX_ENTRANCE_SCREENS_PC = 0x2F0000
OOSX_ENTRANCE_TILES_PC = 0x2F0100
OOSX_ENTRANCE_IDS_PC = 0x2F0200
OOSX_ENTRANCE_COUNT = 127

EXPANDED_ENTRANCE_SIG_PC = 0x01599F
EXPANDED_ENTRANCE_SIG = b"\x22\x08\xF0\x0F\xBD\x00\x80"
EXPANDED_ENTRANCE_ROOMS_PC = 0x078000
VANILLA_ENTRANCE_ROOMS_PC = 0x014813

MODULE_UNDERWORLD_LOAD = 0x06
MODULE_UNDERWORLD = 0x07
MODULE_OVERWORLD = 0x09
MODULE_INTERFACE = 0x0E
MODULE_SPOTLIGHT_CLOSE = 0x0F
MODULE_SPOTLIGHT_OPEN = 0x10
SUB_DISPLAY_MESSAGE = 0x02
DIR_UP = 0x00

DIRECTIONS = {"up": (0, -1), "left": (-1, 0), "down": (0, 1), "right": (1, 0)}
OPPOSITE = {"up": "down", "down": "up", "left": "right", "right": "left"}
SCOPE_FIELDS = ("indoors", "area", "room")
CELL_SIZE = 8
DEFAULT_TOLERANCE = 6
MAX_ATTEMPTS = 96
# A room exit can close the iris, load the next scene and open the iris.
MAX_SETTLE = 28
MAX_TRANSITION_STALL = 3


def matches_scope(observation: dict, scope: dict) -> bool:
    return all(observation.get(key) == value for key, value in scope.items())


def validate_scope(value: object, *, required=False) -> None:
    if (not isinstance(value, dict) or (required and not value)
            or any(key not in SCOPE_FIELDS or type(number) is not int or
                   not 0 <= number <= 0xFFFF for key, number in value.items())):
        raise ValueError("Scope must contain only integer indoors, area and room fields")


def validate_goal(goal: dict) -> None:
    if (not isinstance(goal, dict) or goal.get("kind") not in ("waypoint", "transition")
            or any(type(goal.get(axis)) is not int or not 0 <= goal[axis] <= 0xFFFF
                   for axis in ("x", "y"))):
        raise ValueError("Expected a waypoint or transition with integer x and y")
    tolerance = goal.get("tolerance", DEFAULT_TOLERANCE)
    if type(tolerance) is not int or not 1 <= tolerance <= 32:
        raise ValueError("Goal tolerance must be an integer from 1 to 32")
    validate_scope(goal.get("scope", {}))
    if goal["kind"] == "transition":
        direction = goal.get("direction")
        if not isinstance(direction, str) or direction not in DIRECTIONS:
            raise ValueError("A transition requires a cardinal controller direction")
        validate_scope(goal.get("destination"), required=True)


def snapshot(runtime: Any) -> dict:
    live = runtime.probe()
    fields = (*SCOPE_FIELDS, "x", "y", "module", "sub", "bright_q", "msg_sub")
    observed = {key: live[key] for key in fields}
    if live["msg_sub"]:
        from campaign_respawn import inactive_gameplay_text
        if inactive_gameplay_text(runtime, live):
            observed["msg_sub"] = 0
    return observed


def distance(x: int, y: int, goal: dict) -> int:
    return abs(goal["x"] - x) + abs(goal["y"] - y)


def cell_key(observed: dict, x: int, y: int) -> str:
    # Outside, WRAM room changes for some ordinary walkable area boundaries.
    # Inside the room index disambiguates repeated coordinate ranges.
    scene = observed["room"] if observed["indoors"] else observed["area"]
    return f"{observed['indoors']}:{scene}:{x // CELL_SIZE}:{y // CELL_SIZE}"


def settled(observed: dict) -> bool:
    return (observed["module"] in PLAYABLE_MODULES and observed["sub"] == 0
            and observed["bright_q"] == 0x0F and observed["msg_sub"] == 0)


def position(observed: dict) -> tuple[int, int]:
    return observed["x"], observed["y"]


def previous_result(observed: dict, memory: dict) -> dict | None:
    previous = memory.pop("pending", None)
    if not previous:
        return None
    first, action = previous["before"], previous["action"]
    direction = DIRECTIONS.get(action)
    if direction is None:
        return None
    x, y = position(observed)
    dx, dy = x - first["x"], y - first["y"]
    # Warp coordinates cannot be used as a velocity or collision sample.
    same_scene = matches_scope(observed, {
        key: first[key] for key in SCOPE_FIELDS if key != "room" or first["indoors"]})
    stable = same_scene and settled(observed)
    advance = dx * direction[0] + dy * direction[1]
    blocked = stable and advance <= 0
    if stable:
        key = cell_key(first, first["x"], first["y"])
        attempts = memory["edges"].setdefault(key, {})
        if blocked:
            attempts[action] = attempts.get(action, 0) + 1
        else:
            attempts.pop(action, None)
            if 0 < advance <= 48:
                memory["speed"][action] = round(
                    (memory["speed"].get(action, 1.5) + advance / previous["hold_frames"]) / 2, 3)
    if previous["purpose"] == "push_transition":
        memory["transition_stalls"] = memory["transition_stalls"] + 1 if blocked else 0
    return {"action": action, "origin": first, "delta": [dx, dy],
            "same_scene": same_scene, "confirmed_advance": stable and advance > 0,
            "blocked": blocked}


def movement_action(goal: dict, observed: dict, memory: dict, previous: dict | None) -> tuple[str, int]:
    x, y = position(observed)
    key = cell_key(observed, x, y)
    blocked = memory["edges"].get(key, {})
    tolerance = goal.get("tolerance", DEFAULT_TOLERANCE)
    ranked = []
    for action, (dx, dy) in DIRECTIONS.items():
        # Stay on the desired axis when close enough. Longer bursts sample a
        # new cell during detours, while short terminal bursts reduce overshoot.
        remaining = (goal["x"] - x) * dx + (goal["y"] - y) * dy
        speed = max(0.5, min(3.0, memory["speed"].get(action, 1.5)))
        hold = max(2, min(8, round(remaining / speed))) if remaining > tolerance else 6
        predicted_x, predicted_y = x + round(dx * hold * speed), y + round(dy * hold * speed)
        predicted_key = cell_key(observed, predicted_x, predicted_y)
        revisits = memory["visits"].get(predicted_key, 0)
        evidence = blocked.get(action, 0)
        backtracking = previous is not None and previous["confirmed_advance"] and (
            OPPOSITE[previous["action"]] == action)
        score = (distance(predicted_x, predicted_y, goal) + 9 * revisits
                 + 32 * evidence + 10 * backtracking)
        ranked.append((score, evidence, action, hold))
    _, _, action, hold = min(ranked, key=lambda item: item[:2])
    return action, hold


def choose_action(runtime: Any, goal: dict, memory: dict, *, remaining_frames: int) -> dict:
    """Return one bounded action and update JSON-serializable per-goal memory."""
    validate_goal(goal)
    goal_key = json.dumps(goal, sort_keys=True, separators=(",", ":"))
    if memory.get("goal") != goal_key:
        memory.clear()
        memory.update(goal=goal_key, attempts=0, unsettled=0, visits={}, edges={}, speed={},
                      pushing_transition=False, transition_stalls=0)
    observed = snapshot(runtime)
    previous = previous_result(observed, memory)
    evidence = {"observed": observed, "previous": previous, "attempt": memory["attempts"]}

    def result(status, reason, action=None, hold=0, release=0):
        return {"status": status, "action": action, "hold_frames": hold, "release_frames": release,
                "evidence": {**evidence, "reason": reason}}

    def choose(action, hold, purpose):
        hold = min(hold, remaining_frames)
        release = min(2, remaining_frames - hold) if action != "neutral" else 0
        memory["attempts"] += 1
        memory["pending"] = {"before": observed, "action": action, "hold_frames": hold,
                             "purpose": purpose}
        return result("running", purpose, action, hold, release)

    stable = settled(observed)
    x, y = position(observed)
    tolerance = goal.get("tolerance", DEFAULT_TOLERANCE)
    near = max(abs(goal["x"] - x), abs(goal["y"] - y)) <= tolerance
    is_transition = goal["kind"] == "transition"
    scope = goal.get("scope", {})
    if stable:
        if is_transition:
            start = memory.setdefault("initial_scene", {key: observed[key] for key in SCOPE_FIELDS})
            destination = goal["destination"]
            if matches_scope(start, destination):
                return result("blocked", "destination_matches_start")
            if matches_scope(observed, destination):
                return result("reached", "settled_in_destination")
        if not matches_scope(observed, scope):
            return result("blocked", "unexpected_scene")
        if not is_transition and near:
            return result("reached", "waypoint_tolerance")
    if remaining_frames <= 0 or memory["attempts"] >= MAX_ATTEMPTS:
        return result("blocked", "movement_budget")
    if not stable:
        memory["unsettled"] += 1
        if memory["unsettled"] > MAX_SETTLE:
            return result("blocked", "scene_did_not_settle")
        return choose("neutral", 12, "wait_for_gameplay")
    memory["unsettled"] = 0

    key = cell_key(observed, x, y)
    memory["visits"][key] = memory["visits"].get(key, 0) + 1
    if is_transition:
        direction = goal["direction"]
        axis_x, axis_y = DIRECTIONS[direction]
        lateral = abs((x - goal["x"]) * axis_y + (y - goal["y"]) * axis_x)
        if memory["transition_stalls"] >= MAX_TRANSITION_STALL:
            return result("blocked", "transition_contact_stalled")
        if near or (memory["pushing_transition"] and lateral <= tolerance):
            memory["pushing_transition"] = True
            # Ledge hops and some doors need an unbroken hold: ALTTP resets the
            # push timer whenever the pad is released. Hold longer after each
            # stalled push so the 2-frame release cannot cancel the hop.
            return choose(direction, min(48, 8 + 16 * memory["transition_stalls"]), "push_transition")
    action, hold = movement_action(goal, observed, memory, previous)
    return choose(action, hold, "approach_waypoint")


def emit_walk_progress(
    runtime: Any,
    *,
    step_label: str = "",
    provenance: str = "unknown",
    run_dir: Path | str | None = None,
    extra: dict[str, Any] | None = None,
) -> bool:
    """Write one walk_progress.py record; False only when there is nowhere to write.

    Returns False when walk_progress is unavailable or no run directory is
    known (neither `run_dir` nor `OOS_NATIVE_SESSION_RUN_DIR`). Real write or
    signature errors propagate instead of being swallowed.
    """
    if _walk_progress_mod is None:
        return False
    if run_dir is None and not os.environ.get("OOS_NATIVE_SESSION_RUN_DIR"):
        return False
    probe = runtime.probe() if hasattr(runtime, "probe") else {}
    layer = runtime.u8(WRAM_LAYER) if hasattr(runtime, "u8") else 0
    hp = runtime.u8(SRAM_CUR_HP) if hasattr(runtime, "u8") else 0
    max_hp = runtime.u8(SRAM_MAX_HP) if hasattr(runtime, "u8") else 0
    _walk_progress_mod.emit_progress(
        run_dir,
        step_label=step_label,
        provenance=provenance,
        indoors=bool(probe.get("indoors", 0)),
        room=probe.get("room", 0),
        map_id=probe.get("area", 0),
        x=probe.get("x", 0),
        y=probe.get("y", 0),
        ee=layer,
        module=probe.get("module", 0),
        hp=hp,
        max_hp=max_hp,
        extra=dict(extra) if extra else None,
    )
    return True


def carried_provenance(
    step_provenance: str,
    *,
    run_dir: Path | str | None = None,
    run_provenance: str | None = None,
) -> str:
    """Combine a step's own tag with the run's history (default `unknown`).

    A step taken with normal input is only `natural` when the run itself got
    there naturally: a run that began from a warp, fixture or loaded state stays
    at that weaker tag. Without an explicit `run_provenance` or a recorded
    `<run_dir>/provenance.json`, the history is `unknown`.
    """
    base = run_provenance
    if base is None and run_dir is not None:
        try:
            recorded = json.loads((Path(run_dir) / "provenance.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            recorded = {}
        if isinstance(recorded, dict) and recorded.get("provenance") in PROVENANCE:
            base = recorded["provenance"]
    return combine_provenance(base or "unknown", step_provenance)


def add_motor_cli_args(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register shared motor-primitive CLI flags (e.g. --hp-pin)."""
    parser.add_argument(
        "--hp-pin",
        action="store_true",
        default=False,
        help="Pin Link HP ($7EF36D) at max ($7EF36C), tag provenance=fixture, and record a damage log.",
    )
    return parser


class HpPinFixture:
    """Hold $7EF36D at max HP while recording every damage event and tagging provenance=fixture."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        target_hp: int | None = None,
        run_dir: Path | str | None = None,
    ) -> None:
        self.enabled = bool(enabled)
        self.target_hp = target_hp
        self.run_dir = Path(run_dir) if run_dir is not None else None
        self.damage_log: list[dict[str, Any]] = []
        self.total_damage: int = 0
        self.ticks: int = 0
        self._frame_cursor: int = 0
        self._tagged: bool = False

    @property
    def provenance(self) -> str:
        return "fixture" if self.enabled else "natural"

    def ensure_tagged(self) -> dict[str, Any]:
        record = provenance_record(
            self.provenance,
            reason="hp-pin fixture active ($7EF36D pinned to max HP)" if self.enabled else "natural input only",
            fixtures=["hp_pin"] if self.enabled else [],
            metadata={"damage_events": len(self.damage_log), "total_damage": self.total_damage},
        )
        if self.enabled and self.run_dir is not None and not self._tagged:
            tag_run_provenance(
                self.run_dir,
                "fixture",
                reason="hp-pin fixture active ($7EF36D pinned to max HP)",
                fixtures=["hp_pin"],
            )
            self._tagged = True
        return record

    def tick(self, runtime: Any, *, frames_advanced: int = 0) -> dict[str, Any] | None:
        """Inspect HP, log any damage since last tick, and restore $7EF36D when enabled."""
        self._frame_cursor += max(0, int(frames_advanced))
        self.ticks += 1
        if not self.enabled:
            return None
        self.ensure_tagged()
        max_hp = runtime.u8(SRAM_MAX_HP)
        pin_to = self.target_hp if self.target_hp is not None else max_hp
        if pin_to <= 0:
            return None
        cur_hp = runtime.u8(SRAM_CUR_HP)
        event: dict[str, Any] | None = None
        if cur_hp < pin_to:
            delta = pin_to - cur_hp
            self.total_damage += delta
            event = {
                "frame": self._frame_cursor,
                "indoors": runtime.u8(WRAM_INDOORS),
                "room": runtime.u16(WRAM_ROOM),
                "area": runtime.u8(WRAM_AREA),
                "x": runtime.u16(WRAM_LINK_X),
                "y": runtime.u16(WRAM_LINK_Y),
                "before_hp": pin_to,
                "after_hp": cur_hp,
                "damage": delta,
                "max_hp": max_hp,
            }
            self.damage_log.append(event)
            runtime.w8(SRAM_CUR_HP, pin_to)
        return event

    def summary(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "provenance": self.provenance,
            "hit_count": len(self.damage_log),
            "total_damage": self.total_damage,
            "total_hearts_lost": round(self.total_damage / 8.0, 3),
            "damage_log": list(self.damage_log),
        }


def _step_with_hp_pin(
    runtime: Any,
    frames: int,
    buttons: str | list[str] | tuple[str, ...] = "",
    *,
    hp_pin: HpPinFixture | None = None,
    chunk: int = 4,
) -> int:
    """Advance frames while ticking hp_pin periodically so Link never dies mid-hold."""
    spent = 0
    step_chunk = max(1, int(chunk))
    while spent < frames:
        n = min(step_chunk, frames - spent)
        runtime.step(n, buttons)
        spent += n
        if hp_pin is not None:
            hp_pin.tick(runtime, frames_advanced=n)
    return spent


def is_message_open(runtime: Any, observed: dict[str, Any] | None = None) -> bool:
    """Detect whether a textbox/message is actively open in WRAM ($10=$0E/$11=$02 or $1CD8!=0)."""
    if observed is None:
        module = runtime.u8(WRAM_MODULE)
        sub = runtime.u8(WRAM_SUB)
        msg_sub = runtime.u8(WRAM_MSG_SUB)
        bright_q = runtime.u8(WRAM_BRIGHT)
        live = {
            "module": module,
            "sub": sub,
            "msg_sub": msg_sub,
            "bright_q": bright_q,
        }
    else:
        module = int(observed.get("module", 0))
        sub = int(observed.get("sub", 0))
        msg_sub = int(observed.get("msg_sub", 0))
        live = observed

    if module == MODULE_INTERFACE and sub == SUB_DISPLAY_MESSAGE:
        return True
    if msg_sub != 0:
        try:
            from campaign_respawn import inactive_gameplay_text
            if inactive_gameplay_text(runtime, live):
                return False
        except Exception:
            pass
        return True
    return False


def dismiss_messages(
    runtime: Any,
    *,
    max_presses: int = 40,
    press_frames: int = 3,
    settle_frames: int = 10,
    hp_pin: HpPinFixture | None = None,
    run_dir: Path | str | None = None,
    run_provenance: str | None = None,
) -> dict[str, Any]:
    """Detect open message boxes in WRAM, press A until closed, and log message IDs."""
    message_ids: list[int] = []
    events: list[dict[str, Any]] = []
    presses = 0
    total_frames = 0

    while presses < max_presses and is_message_open(runtime):
        msg_id = runtime.u16(WRAM_MESSAGE)
        module = runtime.u8(WRAM_MODULE)
        sub = runtime.u8(WRAM_SUB)
        msg_sub = runtime.u8(WRAM_MSG_SUB)
        if not message_ids or message_ids[-1] != msg_id:
            message_ids.append(msg_id)
        events.append({
            "press": presses + 1,
            "message_id": msg_id,
            "module": module,
            "sub": sub,
            "msg_sub": msg_sub,
        })
        total_frames += _step_with_hp_pin(runtime, press_frames, "A", hp_pin=hp_pin)
        total_frames += _step_with_hp_pin(runtime, settle_frames, "", hp_pin=hp_pin)
        presses += 1

    still_open = is_message_open(runtime)
    provenance = carried_provenance(
        hp_pin.provenance if hp_pin is not None else "natural",
        run_dir=run_dir,
        run_provenance=run_provenance,
    )
    if presses > 0:
        emit_walk_progress(
            runtime,
            step_label=f"dismiss_messages({len(message_ids)})",
            provenance=provenance,
            run_dir=run_dir,
            extra={"message_ids": list(message_ids)},
        )
    return {
        "ok": not still_open,
        "dismissed": presses > 0 and not still_open,
        "message_ids": message_ids,
        "presses": presses,
        "frames": total_frames,
        "events": events,
        "provenance": provenance,
    }


def ow_entrance_tile_offset(
    link_x: int,
    link_y: int,
    ow_y_off: int,
    ow_y_mask: int,
    ow_x_off: int,
    ow_x_mask: int,
) -> int:
    """Exact Map16 word offset ($7E2000 index) computed by Overworld_UseEntrance (entrances.asm:34-46)."""
    row_off = ((((link_y + 7) - ow_y_off) & ow_y_mask) << 3) & 0xFFFF
    col_off = (((link_x >> 3) - ow_x_off) & ow_x_mask) & 0xFFFF
    return (row_off + col_off) & 0xFFFF


def ow_door_alignment(
    tile_index: int,
    ow_y_off: int,
    ow_x_off: int,
    *,
    x_inset: int = 4,
    approach_dy: int = 16,
) -> dict[str, int]:
    """Compute exact Link X column & Y trigger window for an Overworld_EntranceTileIndex cell."""
    if not 0 <= x_inset <= 15:
        raise ValueError("x_inset must be in 0..15")
    cell = (tile_index & 0x7FFF) // 2
    tile_x = cell % 64
    tile_y = cell // 64
    origin_x = (ow_x_off << 3) & 0xFFFF
    origin_y = ow_y_off & 0xFFFF
    column_x_min = origin_x + tile_x * 16
    column_x_max = column_x_min + 15
    door_y = origin_y + tile_y * 16
    return {
        "tile_index": tile_index & 0xFFFF,
        "tile_x": tile_x,
        "tile_y": tile_y,
        "origin_x": origin_x,
        "origin_y": origin_y,
        "column_x_min": column_x_min,
        "column_x_max": column_x_max,
        "target_x": column_x_min + x_inset,
        "door_y": door_y,
        "approach_y": door_y + approach_dy,
        "trigger_y_min": door_y - 7,
        "trigger_y_max": door_y + 8,
    }


def lookup_ow_entrance(
    rom_bytes: bytes,
    map_id: int,
    entrance_id: int | None = None,
    *,
    parent_area: int | None = None,
) -> dict[str, int | str]:
    """Look up an overworld entrance row from the ROM's base ($1B:B96F) and OOSX ($5E:8000) tables."""
    def u16(pc: int) -> int:
        return int.from_bytes(rom_bytes[pc:pc + 2], "little")

    expanded = rom_bytes[EXPANDED_ENTRANCE_SIG_PC:EXPANDED_ENTRANCE_SIG_PC + len(EXPANDED_ENTRANCE_SIG)] == EXPANDED_ENTRANCE_SIG
    room_table_pc = EXPANDED_ENTRANCE_ROOMS_PC if expanded else VANILLA_ENTRANCE_ROOMS_PC

    tables: list[tuple[str, int, int, int, int]] = [
        ("base", OW_ENTRANCE_SCREENS_PC, OW_ENTRANCE_TILES_PC, OW_ENTRANCE_IDS_PC, OW_ENTRANCE_BASE_COUNT),
    ]
    if (len(rom_bytes) >= OOSX_META_PC + 0x20
            and rom_bytes[OOSX_META_PC:OOSX_META_PC + 6] == b"OOSX\x01\x00"
            and rom_bytes[OOSX_META_PC + 0x0A:OOSX_META_PC + 0x0C] == b"\x00\x01"
            and rom_bytes[OOSX_META_PC + 0x11:OOSX_META_PC + 0x14] == b"\x81\x00\x01"
            and rom_bytes[OOSX_META_PC + 0x1C:OOSX_META_PC + 0x20] == b"\x00\x80\x5E\x00"):
        tables.append(
            ("oosx", OOSX_ENTRANCE_SCREENS_PC, OOSX_ENTRANCE_TILES_PC, OOSX_ENTRANCE_IDS_PC, OOSX_ENTRANCE_COUNT)
        )

    screens_to_match = [map_id]
    if parent_area is not None and parent_area not in screens_to_match:
        screens_to_match.append(parent_area)

    for target_screen in screens_to_match:
        for source, scr_pc, tile_pc, id_pc, count in tables:
            for slot in range(count):
                scr = u16(scr_pc + slot * 2)
                tile_idx = u16(tile_pc + slot * 2)
                eid = rom_bytes[id_pc + slot]
                if scr != target_screen or tile_idx == 0xFFFF or (tile_idx & 0x8000):
                    continue
                if entrance_id is not None and eid != entrance_id:
                    continue
                room_id = u16(room_table_pc + eid * 2) if room_table_pc + eid * 2 + 2 <= len(rom_bytes) else 0
                cell = (tile_idx & 0x7FFF) // 2
                return {
                    "source": source,
                    "slot": slot,
                    "screen": scr,
                    "entrance_id": eid,
                    "tile_index": tile_idx,
                    "tile_x": cell % 64,
                    "tile_y": cell // 64,
                    "room_id": room_id,
                }

    raise KeyError(f"No overworld entrance found for map=0x{map_id:02X}, entrance={entrance_id}")


def _align_link_x(
    runtime: Any,
    target_x: int,
    *,
    tolerance: int = 2,
    max_frames: int = 240,
    hp_pin: HpPinFixture | None = None,
) -> tuple[bool, int]:
    """Align Link's X coordinate to target_x using normal LEFT/RIGHT (and brief DOWN unstick) input."""
    spent = 0
    stalls = 0
    while spent < max_frames:
        if runtime.u8(WRAM_INDOORS) or runtime.u8(WRAM_MODULE) in (
            MODULE_SPOTLIGHT_CLOSE, MODULE_UNDERWORLD_LOAD, MODULE_UNDERWORLD
        ):
            return True, spent
        x = runtime.u16(WRAM_LINK_X)
        dx = target_x - x
        if abs(dx) <= tolerance:
            return True, spent
        direction = "RIGHT" if dx > 0 else "LEFT"
        hold = max(1, min(6, abs(dx), max_frames - spent))
        spent += _step_with_hp_pin(runtime, hold, direction, hp_pin=hp_pin, chunk=2)
        new_x = runtime.u16(WRAM_LINK_X)
        if new_x == x:
            stalls += 1
            if stalls >= 3:
                # Step slightly south to clear doorway jambs, then retry X alignment.
                backoff = min(8, max_frames - spent)
                if backoff <= 0:
                    break
                spent += _step_with_hp_pin(runtime, backoff, "DOWN", hp_pin=hp_pin, chunk=4)
                stalls = 0
        else:
            stalls = 0
    return abs(runtime.u16(WRAM_LINK_X) - target_x) <= tolerance, spent


def enter_ow_door(
    runtime: Any,
    map_id: int,
    entrance_id: int | None = None,
    *,
    rom_bytes: bytes | None = None,
    tile_index: int | None = None,
    expected_room: int | None = None,
    x_inset: int = 4,
    max_align_frames: int = 360,
    max_push_frames: int = 180,
    max_settle_frames: int = 240,
    hp_pin: HpPinFixture | None = None,
    state_lib: Any = None,
    run_dir: Path | str | None = None,
    run_provenance: str | None = None,
) -> dict[str, Any]:
    """Enter an overworld doorway using normal controller input only (provenance=natural).

    Aligns Link's X to the exact Map16 column required by Overworld_UseEntrance
    ($1B:BBF4 / Overworld/entrances.asm), faces UP ($2F == 0), holds UP until
    module $0F / indoor transition triggers, and verifies the resulting room ID.
    """
    if rom_bytes is None and tile_index is None:
        raw_attr = getattr(runtime, "rom_bytes", None)
        if isinstance(raw_attr, (bytes, bytearray)):
            rom_bytes = bytes(raw_attr)
        else:
            rom_path = getattr(runtime, "rom_path", None)
            if rom_path is not None and Path(rom_path).is_file():
                rom_bytes = Path(rom_path).read_bytes()

    entry_info: dict[str, int | str] | None = None
    if tile_index is None:
        if rom_bytes is None:
            raise ValueError("enter_ow_door requires either tile_index or rom_bytes / runtime.rom_path")
        parent_area = runtime.u8(WRAM_AREA)
        entry_info = lookup_ow_entrance(rom_bytes, map_id, entrance_id, parent_area=parent_area)
        tile_index = int(entry_info["tile_index"])
        if expected_room is None:
            expected_room = int(entry_info["room_id"])
        if entrance_id is None:
            entrance_id = int(entry_info["entrance_id"])

    ow_y_off = runtime.u16(WRAM_OW_Y_OFF)
    ow_y_mask = runtime.u16(WRAM_OW_Y_MASK)
    ow_x_off = runtime.u16(WRAM_OW_X_OFF)
    ow_x_mask = runtime.u16(WRAM_OW_X_MASK)
    align = ow_door_alignment(tile_index, ow_y_off, ow_x_off, x_inset=x_inset)

    before = runtime.probe() if hasattr(runtime, "probe") else {
        "x": runtime.u16(WRAM_LINK_X),
        "y": runtime.u16(WRAM_LINK_Y),
        "area": runtime.u8(WRAM_AREA),
        "room": runtime.u16(WRAM_ROOM),
        "indoors": runtime.u8(WRAM_INDOORS),
        "module": runtime.u8(WRAM_MODULE),
    }

    provenance = carried_provenance(
        hp_pin.provenance if hp_pin is not None else "natural",
        run_dir=run_dir,
        run_provenance=run_provenance,
    )
    total_frames = 0

    def _in_transition_or_indoor() -> bool:
        mod = runtime.u8(WRAM_MODULE)
        return bool(runtime.u8(WRAM_INDOORS)) or mod in (
            MODULE_SPOTLIGHT_CLOSE,
            MODULE_UNDERWORLD_LOAD,
            MODULE_UNDERWORLD,
        )

    # Candidate X offsets within the 16-px Map16 column: start with requested x_inset,
    # then fall back to 0 (strict 1-tile door), 8 (centered 2-tile door), 12.
    candidate_insets: list[int] = [x_inset]
    for fallback in (0, 4, 8, 12):
        if fallback not in candidate_insets:
            candidate_insets.append(fallback)

    triggered = _in_transition_or_indoor()
    align_budget = max_align_frames
    push_budget = max_push_frames

    for idx, inset in enumerate(candidate_insets):
        if triggered or push_budget <= 0:
            break
        target_x = align["column_x_min"] + inset
        if idx > 0:
            # Back off slightly south so Link can slide laterally to the new column offset.
            backoff = min(8, align_budget)
            if backoff > 0:
                total_frames += _step_with_hp_pin(runtime, backoff, "DOWN", hp_pin=hp_pin, chunk=4)
                align_budget -= backoff
        _, used = _align_link_x(
            runtime,
            target_x,
            tolerance=2,
            max_frames=min(120, align_budget),
            hp_pin=hp_pin,
        )
        total_frames += used
        align_budget = max(0, align_budget - used)

        # Face UP and hold UP continuously (Overworld/entrances.asm:52-69 requires $2F==0 and UP held).
        stalled_y_frames = 0
        last_y = runtime.u16(WRAM_LINK_Y)
        attempt_push = min(64, push_budget)
        pushed = 0
        while pushed < attempt_push:
            if _in_transition_or_indoor():
                triggered = True
                break
            chunk = min(4, attempt_push - pushed)
            total_frames += _step_with_hp_pin(runtime, chunk, "UP", hp_pin=hp_pin, chunk=chunk)
            pushed += chunk
            push_budget -= chunk
            if _in_transition_or_indoor():
                triggered = True
                break
            cur_y = runtime.u16(WRAM_LINK_Y)
            if cur_y == last_y:
                stalled_y_frames += chunk
                # Allow >= 28 frames for closed wooden doors to animate open before retrying X.
                if stalled_y_frames >= 28:
                    break
            else:
                stalled_y_frames = 0
                last_y = cur_y

    if not triggered:
        after = runtime.probe() if hasattr(runtime, "probe") else {}
        return {
            "ok": False,
            "reason": "door_did_not_trigger",
            "provenance": provenance,
            "map": map_id,
            "entrance": entrance_id,
            "tile_index": tile_index,
            "expected_room": expected_room,
            "room": runtime.u16(WRAM_ROOM),
            "frames": total_frames,
            "alignment": align,
            "computed_offset": ow_entrance_tile_offset(
                runtime.u16(WRAM_LINK_X),
                runtime.u16(WRAM_LINK_Y),
                ow_y_off,
                ow_y_mask,
                ow_x_off,
                ow_x_mask,
            ),
            "before": before,
            "after": after,
        }

    # Wait for indoor room load & spotlight open to settle.
    settled_indoor = False
    waited = 0
    while waited < max_settle_frames:
        if (runtime.u8(WRAM_INDOORS) == 1
                and runtime.u8(WRAM_MODULE) == MODULE_UNDERWORLD
                and runtime.u8(WRAM_SUB) == 0
                and runtime.u8(WRAM_BRIGHT) == 0x0F):
            settled_indoor = True
            break
        chunk = min(8, max_settle_frames - waited)
        total_frames += _step_with_hp_pin(runtime, chunk, "", hp_pin=hp_pin, chunk=4)
        waited += chunk

    actual_room = runtime.u16(WRAM_ROOM)
    room_ok = expected_room is None or actual_room == expected_room
    ok = settled_indoor and room_ok
    reason = "entered_room" if ok else ("room_mismatch" if settled_indoor else "indoor_did_not_settle")

    after = runtime.probe() if hasattr(runtime, "probe") else {
        "x": runtime.u16(WRAM_LINK_X),
        "y": runtime.u16(WRAM_LINK_Y),
        "area": runtime.u8(WRAM_AREA),
        "room": actual_room,
        "indoors": runtime.u8(WRAM_INDOORS),
        "module": runtime.u8(WRAM_MODULE),
    }

    if run_dir is not None:
        tag_run_provenance(
            run_dir,
            provenance,
            reason=f"enter_ow_door(map=0x{map_id:02X}, ent={entrance_id}) -> room 0x{actual_room:02X}",
            fixtures=["hp_pin"] if (hp_pin is not None and hp_pin.enabled) else [],
        )

    if ok and state_lib is not None:
        door_tag = f"ow_{map_id:02X}_ent_{entrance_id:02X}" if entrance_id is not None else f"ow_{map_id:02X}"
        state_lib.save_arrival(
            runtime,
            room=actual_room,
            door=door_tag,
            rom_bytes=rom_bytes,
            provenance=provenance,
        )

    emit_walk_progress(
        runtime,
        step_label=f"enter_ow_door(0x{map_id:02X}->0x{actual_room:02X})",
        provenance=provenance,
        run_dir=run_dir,
        extra={"entrance": entrance_id, "ok": ok, "reason": reason},
    )

    return {
        "ok": ok,
        "reason": reason,
        "provenance": provenance,
        "map": map_id,
        "entrance": entrance_id,
        "tile_index": tile_index,
        "expected_room": expected_room,
        "room": actual_room,
        "frames": total_frames,
        "alignment": align,
        "before": before,
        "after": after,
    }
