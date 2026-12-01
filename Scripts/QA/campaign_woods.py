"""Informed controller for the Lost Woods on the first visit to Mushroom Grotto."""
from __future__ import annotations

from campaign_intro import HARBOR_MAKU_ROMS, HARBOR_MAKU_SHA256, control
from campaign_woods_approach import approach

# Native controller measurements on the eastern approach to the northwest stump.
# The release between turns matters when collision slides Link around a tree.
# Start pose, followed by (direction, hold frames, observed landing pose).
SHRINK = ((914, 2696), (
    ("up", 28, 912, 2672), ("left", 56, 828, 2672), ("up", 56, 824, 2600),
    ("left", 84, 712, 2600), ("down", 12, 712, 2618), ("left", 28, 679, 2624),
    ("up", 12, 679, 2616),
))
NORTH = ((679, 2616), (
    ("right", 32, 688, 2616), ("up", 32, 688, 2608), ("down", 32, 688, 2623),
    ("right", 32, 720, 2624), ("up", 32, 720, 2592), ("right", 44, 786, 2592),
))
# The guard patrols the narrow southern channel. These turns pass its northern
# flank before heading west. The atlas can take over at the open path beyond.
SOUTHERN_CHANNEL = ((786, 3040), (
    ("up", 32, 786, 2992), ("left", 32, 738, 2992), ("up", 32, 738, 2944),
    ("right", 8, 744, 2944), ("left", 8, 732, 2944), ("up", 16, 732, 2920),
    ("up", 8, 729, 2912), ("left", 8, 717, 2912), ("down", 8, 717, 2924),
    ("down", 16, 717, 2948), ("left", 32, 669, 2948), ("left", 16, 648, 2946),
    ("up", 32, 648, 2898), ("up", 32, 648, 2850),
))
# The return through the same channel has the guard on Link's other side.
# Long directional holds get through the contact before the guard can turn.
RETURN_CHANNEL = ((648, 2923), (
    ("right", 12, 656, 2928), ("down", 26, 656, 2952),
    ("right", 26, 695, 2952), ("right", 26, 734, 2952),
    ("down", 26, 744, 2992), ("right", 26, 783, 3000), ("down", 26, 783, 3039),
))
EXITS = (("up", 786, 2592), ("left", 536, 2712), ("down", 792, 3048), ("left", 536, 2712))
INTERMEDIATE_EXITS = {"north": 1, "first-west": 2, "south": 3}


def reached(exit_name, capture, memory):
    """Only a settled west arrival preceded by stage three earns the final exit."""
    state = capture["state"]
    flags = capture.get("observer", {}).get("flags", {})
    area, combo = state.get("area"), flags.get("woods_combo")
    if (state.get("indoors") or state.get("module") != 9 or area not in (0x28, 0x29)
            or flags.get("current_form") != 5):
        memory.pop("woods_final_west", None)
        return False
    stable = state.get("sub") == 0 and state.get("bright_q") == 15
    if exit_name != "exit":
        return area == 0x29 and stable and combo == INTERMEDIATE_EXITS[exit_name]
    if area == 0x29 and stable:
        memory["woods_final_west"] = combo == 3
    return area == 0x28 and combo == 0 and stable and bool(memory.get("woods_final_west"))


def first_visit(rom, state, flags, target):
    return (rom in HARBOR_MAKU_ROMS and state.get("game_state") == 2
            and not state.get("saved_world") and not state["indoors"]
            and bool(flags.get("maku_tree", 0) & 1) and not state.get("crystals", 0) & 2
            and (target[0] == "woods" or target in (
                ("stop", "D1"), ("room", 0x4A), ("credits", None), ("area", 0x29), ("area", 0x28))))


def waypoint(x, y, tolerance):
    return {"kind": "waypoint", "x": x, "y": y, "tolerance": tolerance,
            "scope": {"indoors": 0, "area": 0x29}}


def near(state, x, y, tolerance):
    return abs(state["x"] - x) <= tolerance and abs(state["y"] - y) <= tolerance


def follow(state, lane, path, label, walk, capacity):
    """Rejoin at a measured pose and check the result of every controller burst."""
    origin, moves = path
    index = lane.get("index", 0)
    if "remaining" not in lane:
        target = origin if index == 0 else moves[index - 1][2:]
        if not near(state, *target, 3):
            return walk(waypoint(*target, 2), label)
        if index == len(moves):
            return None
        lane["remaining"] = moves[index][1]
    direction, _, x, y = moves[index]
    hold = min(lane["remaining"], capacity)
    lane["remaining"] -= hold
    if not lane["remaining"]:
        del lane["remaining"]
        lane["index"] = index + 1
    return control(direction, "follow forest path", label, "Check Link's position and form.",
                   hold, min(2, capacity - hold), contact=[x, y])


def navigate(state, flags, memory, walk, capacity):
    if state["area"] != 0x29:
        memory.pop("lost_woods", None)
        goal = approach(state, memory)
        return walk(goal, goal["name"]) if goal else None
    form, combo = flags.get("current_form"), flags.get("woods_combo")
    if form not in (0, 5) or combo not in range(4):
        return None
    lane = memory.setdefault("lost_woods", {})
    stage = [form, combo]
    if lane.get("stage") != stage:
        lane.clear()
        lane["stage"] = stage
    if form == 0:
        pick = follow(state, lane, SHRINK, "Touch the northwest shrinking stump.", walk, capacity)
        return pick or {"status": "blocked", "reason": "northwest_stump_did_not_shrink_link"}
    direction, x, y = EXITS[combo]
    label = f"Take the {('north', 'west', 'south', 'west')[combo]} exit in Minish form."
    if combo == 2 and not lane.get("east_aligned"):
        # The west scroll preserves Y. A few pixels at the east mouth change
        # which side of the narrow first row of trees the walker can follow.
        if state["x"] >= 984 and abs(state["y"] - 2716) <= 12 and state["y"] != 2716:
            delta = 2716 - state["y"]
            return control("down" if delta > 0 else "up", "align forest path", label,
                           "Line up with the east path.", min(capacity, max(1, round(abs(delta) / 1.5))))
        lane["east_aligned"] = True
    if combo == 2 and near(state, *RETURN_CHANNEL[0], 8):
        lane["return_channel"] = True
    path = {0: NORTH, 1: SOUTHERN_CHANNEL}.get(combo)
    if combo == 2 and lane.get("return_channel"):
        path = RETURN_CHANNEL
    if path and not lane.get("path_complete"):
        pick = follow(state, lane, path, label, walk, capacity)
        if pick:
            return pick
        lane["path_complete"] = True
    if combo == 2 and lane.get("path_complete"):
        x, y = RETURN_CHANNEL[1][-1][2:]
    if not lane.get("pushing") and not near(state, x, y, 4):
        return walk(waypoint(x, y, 4), label)
    lane["pushing"] = True
    lane["pushes"] = lane.get("pushes", 0) + 1
    if lane["pushes"] > 8:
        return {"status": "blocked", "reason": "woods_exit_did_not_change_counter_or_area"}
    return control(direction, "cross Lost Woods exit", label,
                   "Read the maze counter and the area after the scroll.", min(32, capacity),
                   woods_combo=combo, current_form=form)
