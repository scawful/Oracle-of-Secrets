"""Bounded informed controller movement for Oracle campaign waypoints.

The policy observes the actual emulator before each decision. It issues no
inputs itself and never edits, loads or restores the playing runtime.
"""
from __future__ import annotations

import json
from typing import Any

from lakesnes_gauntlet import PLAYABLE_MODULES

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
