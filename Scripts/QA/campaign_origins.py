"""Informed controller route to the Shrine of Origins and its Moon Pearl."""
from __future__ import annotations

from campaign_intro import HARBOR_R7_SHA256, control
from campaign_motor import choose_action, matches_scope, settled

ABYSS = {"indoors": 0, "area": 0x40}
SHRINE = {"indoors": 1, "room": 0x005}
OWL_FLAGS = 0x7EF3A7
MOON_PEARL = 0x7EF357
ENTRANCE = 0x7E010E
FORM = 0x7E02B2
MINISH = 5
ABYSS_FORM = 6
PYRAMID_POINTS = ((704, 536), (736, 536), (736, 592), (744, 592))
DESCENT = (("down", 100), ("neutral", 80))
DOOR = (("up", 55), ("neutral", 256))


def near(state, point, tolerance):
    return max(abs(state["x"] - point[0]), abs(state["y"] - point[1])) <= tolerance


def timed_pulse(live, sequence, remaining_frames, skill, cue, expectation):
    cursor = live.get("cursor", 0)
    button, frames = sequence[cursor]
    elapsed = live.get("elapsed", 0)
    hold = min(remaining_frames, frames - elapsed)
    if elapsed + hold == frames:
        live["cursor"] = cursor + 1
        live.pop("elapsed", None)
    else:
        live["elapsed"] = elapsed + hold
    return control(button, skill, cue, expectation, hold, stage=live["stage"],
                   pulse=cursor, pulse_frames_before=elapsed)


def origins_approach(runtime, state, live, atlas, remaining_frames):
    """Plan from the post-Owl pyramid to entrance $76. Retain `live` across checkpoints."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    if (runtime.rom_sha256 != HARBOR_R7_SHA256
            or not runtime.u8(OWL_FLAGS) & 1 or runtime.u8(MOON_PEARL)):
        return blocked("origins_progression_changed") if "stage" in live else None
    if "stage" not in live:
        if (not settled(state) or not matches_scope(state, ABYSS)
                or not (near(state, (704, 496), 24) or near(state, (744, 536), 24))):
            return None
        live["stage"] = 0
        live["cursor"] = 0 if state["y"] < 516 else 1
    if remaining_frames <= 0:
        return None
    if state["msg_sub"] or state["module"] not in (0x06, 0x07, 0x09, 0x0F, 0x10, 0x11):
        return blocked("origins_approach_interrupted")

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        if settled(state) and not matches_scope(state, ABYSS):
            if stage != 3 or not matches_scope(state, SHRINE):
                return blocked("origins_left_expected_scene")
        if stage in (0, 2):
            if stage == 0:
                goals = [{"kind": "waypoint", "x": x, "y": y, "tolerance": 4, "scope": ABYSS}
                         for x, y in PYRAMID_POINTS]
            else:
                if "path" not in live:
                    approach = {"kind": "waypoint", "x": 192, "y": 248,
                                "tolerance": 4, "scope": ABYSS}
                    path = atlas.waypoints(state, approach, max_nodes=48000)
                    if path is None:
                        return blocked("origins_no_walkable_shrine_approach")
                    live["path"] = path
                align = {"kind": "waypoint", "x": 197, "y": 248, "tolerance": 1, "scope": ABYSS}
                goals = live["path"] + [align]
            if cursor < len(goals):
                goal = goals[cursor]
                move = choose_action(runtime, goal, live.setdefault("motor", {}),
                                     remaining_frames=remaining_frames)
                if move["status"] == "running":
                    return control(move["action"], "approach the Shrine of Origins",
                                   "Follow the stairs and paths west of the pyramid.",
                                   "Reach the next walking waypoint.", move["hold_frames"],
                                   move["release_frames"], waypoint=[goal["x"], goal["y"]],
                                   motion=move["evidence"])
                if move["status"] != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            live.pop("path", None)
            live.pop("motor", None)
        else:
            sequence = DESCENT if stage == 1 else DOOR
            if cursor < len(sequence):
                cue = "Descend the pyramid's lower stairs." if stage == 1 else "Walk north through the shrine door."
                return timed_pulse(live, sequence, remaining_frames, "approach the Shrine of Origins",
                                   cue, "Reach the lower path." if stage == 1 else "Enter the shrine.")
            if stage == 1:
                if not settled(state) or not near(state, (743, 600), 6):
                    return blocked("origins_expected_pyramid_landing_missing")
            else:
                if (not settled(state) or not matches_scope(state, SHRINE)
                        or not near(state, (2936, 472), 8) or runtime.u16(ENTRANCE) != 0x76):
                    return blocked("origins_expected_shrine_entrance_missing")
                live["complete"] = True
                return None
        live["stage"] = stage + 1
        live.pop("cursor", None)

# On this ROM the pearl is the room $005 chest, and the two portals
# temporarily shrink Link to pass between the east and west halves.
PEARL_WAYPOINTS = {
    0: (((2928, 192), (2928, 96), (2936, 96)), "Approach the east Minish portal."),
    2: (((2720, 136), (2728, 136)), "Approach the west portal from the passage."),
    4: (((2680, 152),), "Approach the Moon Pearl chest."),
}
PEARL_PULSES = {
    1: ((("down", 30), ("neutral", 40), ("up", 10), ("left", 94), ("neutral", 120)),
        "Cross the narrow west passage while Minish."),
    3: ((("down", 24), ("neutral", 50), ("up", 12)),
        "Use the west portal to return to the Abyss form."),
    5: ((("up", 20), ("neutral", 4), ("a", 4), ("neutral", 120)),
        "Open the Moon Pearl chest."),
    6: ((("a", 4), ("neutral", 16)), "Advance the Moon Pearl message."),
}


def origins_pearl(runtime, state, live, remaining_frames):
    """Return the next ordinary input inside the earned shrine. Persist a separate `live`."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    pearl = runtime.u8(MOON_PEARL)
    if (runtime.rom_sha256 != HARBOR_R7_SHA256 or not matches_scope(state, SHRINE)
            or runtime.u16(ENTRANCE) != 0x76 or state["game_state"] != 2):
        return blocked("origins_left_pearl_route") if "stage" in live else None
    if "stage" not in live:
        if pearl or not settled(state) or not near(state, (2936, 456), 24):
            return None
        live["stage"] = 0
    if remaining_frames <= 0:
        return None
    if state["module"] not in (0x07, 0x0E) or state["msg_sub"] and live["stage"] < 5:
        return blocked("origins_pearl_interrupted")

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        if stage in PEARL_WAYPOINTS:
            points, cue = PEARL_WAYPOINTS[stage]
            if cursor < len(points):
                x, y = points[cursor]
                goal = {"kind": "waypoint", "x": x, "y": y, "tolerance": 4, "scope": SHRINE}
                move = choose_action(runtime, goal, live.setdefault("motor", {}),
                                     remaining_frames=remaining_frames)
                if move["status"] == "running":
                    return control(move["action"], "seek the Moon Pearl", cue, "Reach the next waypoint.",
                                   move["hold_frames"], move["release_frames"], waypoint=[x, y],
                                   motion=move["evidence"])
                if move["status"] != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            live.pop("motor", None)
            if stage == 0 and runtime.u8(FORM) != MINISH:
                return blocked("origins_minish_portal_did_not_transform")
        else:
            sequence, cue = PEARL_PULSES[stage]
            if stage == 6:
                if not pearl:
                    return blocked("origins_chest_did_not_award_pearl")
                if settled(state):
                    live["complete"] = True
                    return None
                if live.get("text_taps", 0) >= 12:
                    return blocked("origins_pearl_message_did_not_settle")
                if cursor == len(sequence):
                    live["text_taps"] = live.get("text_taps", 0) + 1
                    live.pop("cursor", None)
                    continue
            if cursor < len(sequence):
                return timed_pulse(live, sequence, remaining_frames, "seek the Moon Pearl", cue,
                                   "Confirm the passage, transformation, or reward.")
            if stage == 1 and (not settled(state) or state["x"] >= 2768 or runtime.u8(FORM) != MINISH):
                return blocked("origins_minish_passage_incomplete")
            if stage == 3 and runtime.u8(FORM) != ABYSS_FORM:
                return blocked("origins_west_portal_did_not_restore_form")
        live["stage"] = stage + 1
        live.pop("cursor", None)


RETURN_WAYPOINTS = {
    0: ((2720, 136), (2728, 136)),
    2: ((2936, 136), (2936, 288), (2936, 440)),
}
RETURN_PULSES = {
    1: ((("down", 24), ("neutral", 60), ("up", 26), ("right", 112), ("neutral", 120)),
        "Shrink at the west portal and cross back to the east room."),
    3: ((("down", 90), ("neutral", 260)), "Leave by the south entrance."),
}


def origins_exit(runtime, state, live, remaining_frames):
    """Leave the shrine after earning the Moon Pearl. Persist a separate `live`."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    if (runtime.rom_sha256 != HARBOR_R7_SHA256 or not runtime.u8(MOON_PEARL)
            or state["game_state"] != 2):
        return blocked("origins_exit_progression_changed") if "stage" in live else None
    if "stage" not in live:
        if (not settled(state) or not matches_scope(state, SHRINE)
                or runtime.u16(ENTRANCE) != 0x76 or not near(state, (2680, 136), 8)):
            return None
        live["stage"] = 0
    if remaining_frames <= 0:
        return None
    if state["msg_sub"] or state["module"] not in (0x07, 0x08, 0x09, 0x0F, 0x10):
        return blocked("origins_exit_interrupted")

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        if settled(state) and not matches_scope(state, SHRINE):
            if stage != 3 or not matches_scope(state, ABYSS):
                return blocked("origins_exit_left_expected_scene")
        if stage in RETURN_WAYPOINTS:
            points = RETURN_WAYPOINTS[stage]
            if cursor < len(points):
                x, y = points[cursor]
                goal = {"kind": "waypoint", "x": x, "y": y, "tolerance": 4, "scope": SHRINE}
                move = choose_action(runtime, goal, live.setdefault("motor", {}),
                                     remaining_frames=remaining_frames)
                if move["status"] == "running":
                    return control(move["action"], "leave the Shrine of Origins",
                                   "Return through the shrine toward the entrance.",
                                   "Reach the next waypoint.", move["hold_frames"],
                                   move["release_frames"], waypoint=[x, y], motion=move["evidence"])
                if move["status"] != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            live.pop("motor", None)
            if stage == 2 and runtime.u8(FORM) != ABYSS_FORM:
                return blocked("origins_exit_east_portal_did_not_restore_form")
        else:
            sequence, cue = RETURN_PULSES[stage]
            if cursor < len(sequence):
                return timed_pulse(live, sequence, remaining_frames, "leave the Shrine of Origins",
                                   cue, "Confirm the return passage or exterior landing.")
            if stage == 1:
                if not settled(state) or not near(state, (2856, 120), 8) or runtime.u8(FORM) != MINISH:
                    return blocked("origins_exit_return_passage_incomplete")
            else:
                if not settled(state) or not matches_scope(state, ABYSS) or not near(state, (200, 235), 8):
                    return blocked("origins_expected_shrine_exit_missing")
                live["complete"] = True
                return None
        live["stage"] = stage + 1
        live.pop("cursor", None)
