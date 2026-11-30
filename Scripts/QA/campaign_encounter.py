"""Read-only encounter skills that issue one bounded controller decision at a time."""
from __future__ import annotations

import json

import campaign_motor as motor

# Known low-level target identities. Ambiguous actors, bosses and projectiles
# require dedicated tactics (bosses: combat_lab.py and combat_profiles/). Oracle's $11 and $7B repurpose other subtypes.
HOSTILE = {(0x6D, 0), (0x6E, 0), (0x6F, 0), (0x11, 0), (0x11, 1)}
NPC = {(0x76, 0)}
FACING = {"up": 0, "down": 2, "left": 4, "right": 6}
# ItemBindings_ActionTable and Core/sram.asm. The running Y action is not the
# menu cursor. Check both the logical slot and that slot's persisted ownership.
TOOLS = {
    "boomerang": (0x02, 0x02, 0x7EF341, (1, 2)),
    "fire_rod": (0x09, 0x05, 0x7EF345, (1,)),
    "ice_rod": (0x0A, 0x06, 0x7EF346, (1,)),
}
MAX_DECISIONS = 48
MAX_ATTACKS = 6
MAX_INTERACTIONS = 3


def validate_goal(goal: dict) -> None:
    kind = goal.get("kind")
    if kind not in ("combat", "interact", "equip"):
        raise ValueError("Expected combat, interact, or equip encounter goal")
    motor.validate_scope(goal.get("scope", {}), required=kind == "interact")
    if kind == "equip" and goal.get("tool") not in TOOLS:
        raise ValueError("Unsupported equipment target")
    if kind == "combat" and goal.get("weapon", "sword") not in ("sword", *TOOLS):
        raise ValueError("Unsupported encounter weapon")
    if kind == "combat" and "sprite" in goal:
        sprite_pair(goal, HOSTILE)
    if kind != "interact":
        return
    if goal.get("target") == "npc":
        sprite_pair(goal, NPC)
        message = goal.get("message")
        if message is not None and (type(message) is not int or not 0 <= message <= 0x0FFF):
            raise ValueError("Invalid NPC message ID")
    elif goal.get("target") == "chest":
        if (goal["scope"].get("indoors") != 1 or "room" not in goal["scope"]
                or any(type(goal.get(key)) is not int or not 0 <= goal[key] <= 0xFFFF
                       for key in ("x", "y", "chest_entry"))
                or not goal["chest_entry"]
                or goal.get("face", "up") not in FACING):
            raise ValueError("Chest goal needs a room, interaction XY, live chest entry and facing")
    else:
        raise ValueError("Expected chest or NPC interaction")


def sprite_pair(goal: dict, allowed: set) -> tuple[int, int]:
    sprite = goal.get("sprite")
    if (not isinstance(sprite, (list, tuple)) or len(sprite) != 2
            or any(type(value) is not int for value in sprite) or tuple(sprite) not in allowed):
        raise ValueError("Unsupported sprite type/subtype")
    return tuple(sprite)


def scene(state: dict) -> tuple[int, int]:
    return state["indoors"], state["room"] if state["indoors"] else state["area"]


def available_chests(runtime, state: dict) -> list[dict]:
    """Decode confirmed, unopened 2×2 chest targets on Link's current floor."""
    if state["module"] != 7 or state["indoors"] != 1 or not motor.settled(state):
        return []
    # The layer-zero layout and approach offset are verified against the b68
    # Link's House chest. Other layers need their own movement proof.
    if runtime.u8(0x7E00EE) != 0:
        return []

    # RoomDraw_Chest and Underworld_SetChestAttributes use $0496 as the
    # byte length of the $06E0 chest table. $0498 also includes key locks.
    length = runtime.u16(0x7E0496)
    if length not in (2, 4, 6, 8, 10, 12):
        return []
    entries = [runtime.u16(0x7E06E0 + offset) for offset in range(0, length, 2)]
    flags = runtime.u16(0x7E0402)
    goals = []
    for slot, entry in enumerate(entries):
        if not entry or entry & 0xE001 or flags & (0x100 << slot) or entries.count(entry) != 1:
            continue
        tile = entry // 2
        ty, tx = divmod(tile, 64)
        if not 1 <= tx <= 61 or not 1 <= ty <= 60:
            continue
        marker = 0x58 + slot
        # $7F2000 + tile is the collision attribute on this verified layer.
        # The native projector marks two rows/columns for a small chest. A
        # big chest loses its high pointer bit after projection, so require
        # the exact footprint and reject the wider/longer marker pattern.
        if any((runtime.u8(0x7F2000 + tile + dy * 64 + dx) == marker)
               != (dx < 2 and dy < 2) for dy in range(3) for dx in range(4)):
            continue
        goals.append({
            "kind": "interact", "target": "chest",
            "scope": {"indoors": 1, "room": state["room"]},
            "x": (state["x"] & ~0x1FF) + tx * 8,
            "y": (state["y"] & ~0x1FF) + ty * 8 + 8,
            "face": "up", "chest_entry": entry,
        })
    return goals


def choose_action(runtime, goal: dict, memory: dict, *, remaining_frames: int) -> dict:
    """Return a motor-compatible decision. Runtime access is through reads only."""
    validate_goal(goal)
    goal_key = json.dumps(goal, sort_keys=True)
    if memory.get("goal") != goal_key:
        memory.clear()
        memory.update(goal=goal_key, attempts=0, attacks=0, contacts=0, stalls=0,
                      directions={}, retreated=False)
    state = motor.snapshot(runtime)
    state.update(face=runtime.u8(0x7E002F), hp=runtime.u8(0x7EF36D),
                 link_state=runtime.u8(0x7E005D), mask=runtime.u8(0x7E02B2))
    prior = memory.pop("pending", None)
    evidence = {"observed": state, "attempt": memory["attempts"]}
    kind = goal["kind"]

    def result(status, reason, action=None, hold=0, release=0):
        return {"status": status, "action": action, "hold_frames": hold, "release_frames": release,
                "evidence": {**evidence, "reason": reason}}

    def move(action, hold, why):
        hold = min(remaining_frames, hold)
        release = min(6 if action in ("b", "y", "a", "start") else 2, remaining_frames - hold)
        memory["attempts"] += 1
        memory["pending"] = {"reason": why, "position": [state["x"], state["y"]],
                             "hp": state["hp"], "action": action}
        return result("running", why, action, hold, release)

    stable = motor.settled(state)
    if state["module"] == 0x12:
        return result("blocked", "game_over")
    if stable and not motor.matches_scope(state, goal.get("scope", {})):
        return result("blocked", "unexpected_scene")
    if remaining_frames <= 0 or memory["attempts"] >= MAX_DECISIONS:
        return result("blocked", "encounter_budget")

    if kind == "equip":
        logical, action, address, owned = TOOLS[goal["tool"]]
        if runtime.u8(address) not in owned:
            return result("blocked", "tool_not_owned")
        current = runtime.u8(0x7E0202)
        equipped = runtime.u8(0x7E0303)
        evidence["selection"] = {"cursor": current, "y_dispatch": equipped}
        if stable and current == logical and equipped == action:
            return result("reached", "target_verified_after_close" if memory.get("menu_opened")
                          else "already_equipped")
        menu = runtime.u8(0x7E0200)
        if menu == 4 and state["module"] == 0x0E:
            memory["menu_opened"] = True
            if current == logical:
                memory["close_requested"] = True
                return move("start", 2, "close_items_to_verify")
            tried = memory["directions"].setdefault(str(current), [])
            for direction in ("down", "up", "right", "left"):
                if direction not in tried:
                    tried.append(direction)
                    return move(direction, 2, "move_items_cursor")
            return result("blocked", "no_supported_cursor_edge")
        if stable and not memory.get("open_requested"):
            memory["open_requested"] = True
            return move("start", 2, "open_items")
        if state["module"] == 0x0E and menu in (6, 8, 0x0A, 0x0C) and not memory.get("close_requested"):
            return result("blocked", "unexpected_menu_page")
        if stable and memory.get("close_requested"):
            return result("blocked", "selection_not_committed")
        return move("neutral", 12, "wait_for_menu_transition")

    if kind == "interact" and goal["target"] == "chest":
        if motor.matches_scope(state, goal["scope"]):
            entries = [runtime.u16(0x7E06E0 + 2 * index) for index in range(6)]
            flags = runtime.u16(0x7E0402)
            evidence["chest"] = {"entry": goal["chest_entry"], "observed_entries": entries, "room_flags": flags}
            if entries.count(goal["chest_entry"]) != 1:
                return result("blocked", "chest_entry_missing_or_ambiguous")
            slot = entries.index(goal["chest_entry"])
            flag = 0x100 << slot  # RoomFlagMask, usdasm $009900.
            evidence["chest"]["flag"] = flag
            if flags & flag:
                return result("reached", "chest_flag_set_after_input" if memory["contacts"]
                              else "chest_already_open")
        elif stable:
            return result("blocked", "chest_scene_changed")
    if kind == "interact" and goal["target"] == "npc" and memory["contacts"]:
        if scene(state) == tuple(memory["scene"]) and runtime.u8(0x7E1CD8):
            message = runtime.u16(0x7E1CF0)
            evidence["message"] = message
            if goal.get("message", message) == message:
                return result("reached", "npc_dialogue_opened")
            return result("blocked", "unexpected_dialogue")

    if not stable or state["link_state"] != 0 or not state["hp"]:
        return move("neutral", 10, "wait_for_control")

    target = None
    if kind == "combat" or goal.get("target") == "npc":
        identity = tuple(goal["sprite"]) if "sprite" in goal else None
        allowed = HOSTILE if kind == "combat" else NPC
        choices = []
        for sprite in runtime.list_active_sprites():
            pair = (sprite["type"], sprite["subtype"])
            if pair not in allowed or (identity is not None and pair != identity):
                continue
            distance = abs(sprite["x"] - state["x"]) + abs(sprite["y"] - state["y"])
            locked = memory.get("target") == [sprite["slot"], *pair]
            if locked or (not memory.get("target") and distance <= 96 and sprite["state"] == 9):
                choices.append((distance, sprite, pair))
        if "scene" in memory and scene(state) != tuple(memory["scene"]):
            return result("blocked", "scene_changed_while_targeting")
        if not choices:
            return result("blocked", "target_disappeared_unverified" if memory.get("target")
                          else "no_supported_target_in_range")
        _, target, pair = min(choices, key=lambda item: item[0])
        target = dict(target, hp=runtime.u8(0x7E0E50 + target["slot"]))
        memory["target"] = [target["slot"], *pair]
        memory["scene"] = list(scene(state))
        evidence["target"] = target
        if kind == "combat" and memory["attacks"]:
            if target["state"] in (6, 7) and target["hp"] == 0:
                return result("reached", "same_sprite_defeat_state_observed")
            if target["hp"] < memory.get("prior_target_hp", target["hp"]):
                evidence["target_hp_drop"] = memory["prior_target_hp"] - target["hp"]
        memory["prior_target_hp"] = target["hp"]
        if kind == "combat" and target["state"] not in (9, 0x0B):
            return move("neutral", 10, "wait_for_target_state")
    if prior and prior["action"] in FACING and [state["x"], state["y"]] == prior["position"]:
        memory["stalls"] += 1
        if memory["stalls"] >= 3:
            return result("blocked", "approach_stalled")
    else:
        memory["stalls"] = 0

    if kind == "combat":
        if state["mask"]:
            return result("blocked", "masked_combat_unverified")
        weapon = goal.get("weapon", "sword")
        if weapon == "sword":
            if runtime.u8(0x7EF359) not in (1, 2, 3, 4):
                return result("blocked", "sword_not_owned")
            action, reach = "b", 23
        else:
            logical, selected, address, owned = TOOLS[weapon]
            if (runtime.u8(address) not in owned or runtime.u8(0x7E0202) != logical
                    or runtime.u8(0x7E0303) != selected):
                return result("blocked", "requested_y_tool_not_selected")
            if weapon in ("fire_rod", "ice_rod") and runtime.u8(0x7EF36E) == 0:
                return result("blocked", "magic_empty")
            action, reach = "y", 60

    desired = target if target is not None else goal
    dx, dy = desired["x"] - state["x"], desired["y"] - state["y"]
    facing = ("right" if dx > 0 else "left") if abs(dx) > abs(dy) else ("down" if dy > 0 else "up")
    chest = kind == "interact" and goal.get("target") == "chest"
    close = abs(dx) + abs(dy) <= (reach if kind == "combat" else 5 if chest else 19)
    if chest and close:
        face = goal.get("face", "up")
        step_x, step_y = motor.DIRECTIONS[face]
        if dx * step_x + dy * step_y > 0:
            # Link can be close enough geometrically while the facing tile
            # probe is still short of the chest. Step onto the approach line
            # before consuming a contact attempt.
            return move(face, 1, "approach_chest_contact_line")
    if kind == "combat" and (state["hp"] <= 4 or (prior and state["hp"] < prior["hp"])):
        if memory["retreated"] or state["hp"] <= 4 and not close:
            return result("blocked", "retreated_for_health")
        memory["retreated"] = True
        return move(motor.OPPOSITE[facing], 8, "retreat_after_damage")
    if not close:
        return move(facing, min(5, max(1, max(abs(dx), abs(dy)) // 2)), "approach_target")
    if chest:
        facing = goal.get("face", "up")
    if state["face"] != FACING[facing]:
        return move(facing, 1, "face_target")
    if kind == "combat":
        if memory["attacks"] >= MAX_ATTACKS:
            return result("blocked", "attack_outcome_unverified")
        memory["attacks"] += 1
        return move(action, 3, "attack_with_verified_weapon")
    if memory["contacts"] >= MAX_INTERACTIONS:
        return result("blocked", "interaction_outcome_unverified")
    memory["contacts"] += 1
    return move("a", 2, "interact_with_target")


# Also expose the shorter director-facing name.
decide = choose_action


# The edge contract below is the reciprocal outer-door subset of
# Scripts/Rooms/alttp_room_corpus.py. Stair locks, inside halves and wrap are
# deliberately unknown because a room pair alone cannot prove those paths.
NEIGHBORS = {
    "North": (-16, "South"), "South": (16, "North"),
    "West": (-1, "East"), "East": (1, "West"),
}


def check_small_key_seam(source: dict, destination: dict, door_index: int, keys: int) -> dict:
    """Check a paired $1C seam in two unmodified z3ed room descriptions."""
    if type(keys) is not int or not 0 <= keys <= 255:
        raise ValueError("Expected a nonnegative dungeon small-key count")

    def outcome(status, reason, cost=None):
        return {"status": status, "reason": reason, "key_cost_if_closed": cost,
                "geometry_verified": False}

    room, target_room = source.get("room_id"), destination.get("room_id")
    room_ids = (room, target_room)
    if any(type(value) is not int or not 0 <= value <= 0xFF for value in room_ids):
        return outcome("unknown", "unsupported_room_indices")
    if any(doc.get("status") != "success" for doc in (source, destination)):
        return outcome("unknown", "room_decode_unavailable")
    candidates = [door for door in source.get("doors", []) if door.get("index") == door_index]
    if len(candidates) != 1:
        return outcome("unknown", "source_door_ambiguous")

    def outer(door):
        direction, position = door.get("direction"), door.get("position")
        return (type(position) is int and 0 <= position < 12 and direction in NEIGHBORS
                and ((position < 6) == (direction in ("North", "West"))))

    first = candidates[0]
    direction = first.get("direction")
    if not outer(first) or first.get("type_id") != "0x1C":
        return outcome("unknown", "unsupported_door")
    offset, opposite = NEIGHBORS[direction]
    if room + offset != target_room or (abs(offset) == 1 and room // 16 != target_room // 16):
        return outcome("unknown", "not_adjacent")
    facing_doors = [door for door in destination.get("doors", [])
                    if door.get("direction") == opposite and outer(door)
                    and door["position"] % 3 == first["position"] % 3]
    if len(facing_doors) != 1 or facing_doors[0].get("type_id") != "0x1C":
        return outcome("unknown", "reciprocal_small_key_door_unverified")
    if keys == 0:
        return outcome("blocked_if_closed", "small_key_required", 1)
    return outcome("key_available", "one_key_covers_this_seam_if_closed", 1)
