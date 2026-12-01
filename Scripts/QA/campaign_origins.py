"""Informed controller route to the Shrine of Origins and its Moon Pearl."""
from __future__ import annotations

from campaign_intro import EXTRA_HARBOR_ROMS, HARBOR_R7_ROMS, control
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
    if (runtime.rom_sha256 not in HARBOR_R7_ROMS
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
    if (runtime.rom_sha256 not in HARBOR_R7_ROMS or not matches_scope(state, SHRINE)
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
    if (runtime.rom_sha256 not in HARBOR_R7_ROMS or not runtime.u8(MOON_PEARL)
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


MINISH_BRIDGE = {"indoors": 0, "area": 0x51}
FOREST = {"indoors": 0, "area": 0x58}
BRIDGE_WAYPOINTS = {
    1: ((704, 1112), (704, 1128), (651, 1128), (656, 1212),
        (568, 1240), (553, 1240), (553, 1224), (560, 1224)),
    3: ((553, 1272),),
    5: ((896, 1352), (896, 1428)),
}
BRIDGE_PULSES = {
    2: (("down", 15), ("left", 4), ("up", 30), ("neutral", 90)),
    6: (("down", 14), ("right", 42), ("up", 12), ("right", 1), ("neutral", 120)),
    7: (("down", 10), ("left", 75), ("down", 100), ("neutral", 90)),
}


def route_dialogue(state, live, remaining_frames, skill):
    """Advance one bounded dialogue interaction or its opening/closing animation."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if state["msg_sub"]:
        attempts = live.get("text_taps", 0)
        if attempts >= 100:
            return blocked("origins_forest_dialogue_did_not_clear")
        hold = min(4, remaining_frames)
        live["text_taps"] = attempts + 1
        return control("a", skill, "A textbox is active on the route.",
                       "Advance the current textbox.", hold, min(16, remaining_frames - hold))
    if state["module"] == 0x0E:
        waited = live.get("text_load_frames", 0)
        if waited >= 180:
            return blocked("origins_forest_dialogue_did_not_load")
        hold = min(12, remaining_frames, 180 - waited)
        live["text_load_frames"] = waited + hold
        return control("neutral", skill, "The textbox is opening or closing.",
                       "Let the text transition settle.", hold)
    live.pop("text_load_frames", None)


def origins_forest(runtime, state, live, atlas, remaining_frames):
    """Cross the Minish bridge and enter the Forest of Dreams after the Pearl."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    if (runtime.rom_sha256 not in HARBOR_R7_ROMS or not runtime.u8(MOON_PEARL)
            or state["game_state"] != 2):
        return blocked("origins_forest_progression_changed") if "stage" in live else None
    if "stage" not in live:
        if not settled(state):
            return None
        if matches_scope(state, ABYSS) and near(state, (200, 235), 12):
            live["stage"] = 0
        elif matches_scope(state, MINISH_BRIDGE) and near(state, (704, 1032), 16):
            live["stage"] = 1
        else:
            return None
    if remaining_frames <= 0:
        return None
    dialogue = route_dialogue(state, live, remaining_frames, "read the Minish tutorial")
    if dialogue is not None:
        return dialogue
    if state["module"] != 9:
        return blocked("origins_forest_left_overworld")

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        scope = ABYSS if stage == 0 else MINISH_BRIDGE
        if stage == 0 and settled(state) and matches_scope(state, MINISH_BRIDGE):
            live["stage"] = 1
            live.pop("path", None)
            live.pop("cursor", None)
            live.pop("motor", None)
            continue
        if settled(state) and not matches_scope(state, scope):
            if stage != 7 or not matches_scope(state, FOREST):
                return blocked("origins_forest_left_expected_area")

        if stage == 1 and runtime.u8(FORM) == MINISH and near(state, (553, 1231), 16):
            live["stage"], live["cursor"] = 2, 3
            live.pop("motor", None)
            continue
        if stage in BRIDGE_WAYPOINTS or stage == 0:
            if stage == 0:
                if "path" not in live:
                    seam = {"kind": "waypoint", "x": 704, "y": 1000, "tolerance": 4,
                            "scope": ABYSS}
                    path = atlas.waypoints(state, seam, max_nodes=48000)
                    if path is None:
                        return blocked("origins_forest_no_walkable_bridge_approach")
                    live["path"] = [goal for goal in path if not near(goal, (704, 1000), 5)] + [seam]
                goals = live["path"]
            else:
                goals = [{"kind": "waypoint", "x": x, "y": y, "tolerance": 4, "scope": scope}
                         for x, y in BRIDGE_WAYPOINTS[stage]]
            if cursor < len(goals):
                goal = goals[cursor]
                movement = choose_action(runtime, goal, live.setdefault("motor", {}),
                                         remaining_frames=remaining_frames)
                if movement["status"] == "running":
                    return control(movement["action"], "approach the Forest of Dreams",
                                   "Follow the path through the Abyss.", "Reach the next walking waypoint.",
                                   movement["hold_frames"], movement["release_frames"],
                                   waypoint=[goal["x"], goal["y"]], motion=movement["evidence"])
                if movement["status"] != "reached":
                    return movement
                live["cursor"] = cursor + 1
                continue
            live.pop("motor", None)
            if stage == 0:
                spent = live.get("seam_frames", 0)
                if spent >= 180:
                    return blocked("origins_forest_bridge_area_did_not_load")
                hold = min(remaining_frames, 12, 180 - spent)
                live["seam_frames"] = spent + hold
                return control("down" if settled(state) else "neutral", "cross to the Minish bridge",
                               "Continue south past the terrace.", "Enter area $51.", hold)
        elif stage == 4:
            if runtime.u8(FORM) != MINISH or not 1267 <= state["y"] <= 1276:
                return blocked("origins_forest_minish_bridge_lost_alignment")
            if state["x"] < 887:
                spent = live.get("cross_frames", 0)
                if spent >= 600:
                    return blocked("origins_forest_minish_bridge_did_not_cross")
                hold = min(remaining_frames, 24, 600 - spent)
                live["cross_frames"] = spent + hold
                return control("right", "cross the Minish bridge", "Walk east on the narrow bridge.",
                               "Reach the east bank.", hold)
        else:
            sequence = BRIDGE_PULSES[stage]
            if cursor < len(sequence):
                cue = {2: "Step onto the west stump from below.",
                       6: "Step onto the east stump to grow.",
                       7: "Continue south from the east bank."}[stage]
                return timed_pulse(live, sequence, remaining_frames, "approach the Forest of Dreams",
                                   cue, "Confirm the transformation or forest arrival.")
            if stage == 2 and runtime.u8(FORM) != MINISH:
                return blocked("origins_forest_west_stump_did_not_shrink")
            if stage == 6 and runtime.u8(FORM) != ABYSS_FORM:
                return blocked("origins_forest_east_stump_did_not_restore_form")
            if stage == 7:
                if not settled(state) or not matches_scope(state, FOREST) or not near(state, (846, 1544), 12):
                    return blocked("origins_expected_forest_arrival_missing")
                live["complete"] = True
                return None
        live["stage"] = stage + 1
        live.pop("cursor", None)


SOUTHWEST_OWL = {"indoors": 0, "area": 0x50}
OWL_ROUTE_WAYPOINTS = {1: ((600, 1664),), 3: ((284, 1672), (284, 1548))}
OWL_ROUTE_PULSES = {
    0: (("down", 65), ("left", 45)),
    2: (("left", 110), ("a", 4), ("neutral", 40), ("a", 4), ("left", 60)),
    4: (("up", 90), ("neutral", 60)),
}
SWORD = 0x7EF359
OWL_FROM_MAKU = 20


def origins_forest_owl(runtime, state, live, atlas, remaining_frames):
    """Find and hear the second Eon Owl from the earned Forest of Dreams arrival."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    if (runtime.rom_sha256 not in HARBOR_R7_ROMS or not runtime.u8(MOON_PEARL)
            or runtime.u8(SWORD) or state["game_state"] != 2):
        return blocked("origins_owl_progression_changed") if "stage" in live else None
    owl_heard = bool(runtime.u8(OWL_FLAGS) & 2)
    if "stage" not in live:
        if owl_heard or not settled(state) or not matches_scope(state, FOREST):
            return None
        if near(state, (847, 1544), 12):
            live["stage"] = 0
        elif runtime.rom_sha256 in GIRL_MAKU_PEARL_ROMS:
            live["stage"] = OWL_FROM_MAKU  # landed from Girl Maku's north mouth
        else:
            return None
    if remaining_frames <= 0:
        return None
    dialogue = route_dialogue(state, live, remaining_frames, "hear the Eon Owl")
    if dialogue is not None:
        return dialogue
    if state["module"] != 9:
        return blocked("origins_owl_left_overworld")

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        if stage == OWL_FROM_MAKU:
            if settled(state) and matches_scope(state, SOUTHWEST_OWL):
                live["stage"] = 5
                for key in ("cursor", "path", "motor"):
                    live.pop(key, None)
                continue
            if settled(state) and not matches_scope(state, FOREST):
                return blocked("origins_owl_left_expected_area")
            if "path" not in live:
                seam = atlas.seam_goal(state, 0x50) if settled(state) else None
                path = atlas.waypoints(state, seam, max_nodes=48000) if seam else None
                if path is None:
                    return blocked("origins_owl_no_forest_route_to_50")
                live["path"] = path + [seam]
            goals = live["path"]
            if cursor >= len(goals):
                return blocked("origins_owl_seam_to_50_incomplete")
            move = choose_action(runtime, goals[cursor], live.setdefault("motor", {}),
                                 remaining_frames=remaining_frames)
            if move["status"] == "running":
                return control(move["action"], "find the Eon Owl", "Walk north out of the forest.",
                               "Reach area $50.", move["hold_frames"], move["release_frames"],
                               waypoint=[goals[cursor]["x"], goals[cursor]["y"]], motion=move["evidence"])
            if move["status"] != "reached":
                return move
            live["cursor"] = cursor + 1
            continue
        scope = SOUTHWEST_OWL if stage == 5 else FOREST
        cue = "Follow the western paths toward the Eon Owl."
        if settled(state) and not matches_scope(state, scope):
            if stage != 4 or not matches_scope(state, SOUTHWEST_OWL):
                return blocked("origins_owl_left_expected_area")
        if stage in OWL_ROUTE_PULSES:
            sequence = OWL_ROUTE_PULSES[stage]
            if cursor < len(sequence):
                return timed_pulse(live, sequence, remaining_frames, "find the Eon Owl",
                                   cue, "Reach the next part of the forest route.")
            if stage == 4 and (not settled(state) or not matches_scope(state, SOUTHWEST_OWL)
                               or not near(state, (284, 1495), 12)):
                return blocked("origins_owl_expected_area_missing")
        else:
            if stage == 5:
                if owl_heard and settled(state):
                    live["complete"] = True
                    return None
                if "path" not in live:
                    goal = {"kind": "waypoint", "x": 176, "y": 1280,
                            "tolerance": 4, "scope": SOUTHWEST_OWL}
                    path = atlas.waypoints(state, goal, max_nodes=48000)
                    if path is None:
                        return blocked("origins_owl_no_walkable_path")
                    live["path"] = path
                goals = live["path"]
            else:
                goals = [{"kind": "waypoint", "x": x, "y": y,
                          "tolerance": 4, "scope": scope}
                         for x, y in OWL_ROUTE_WAYPOINTS[stage]]
            if cursor < len(goals):
                goal = goals[cursor]
                move = choose_action(runtime, goal, live.setdefault("motor", {}),
                                     remaining_frames=remaining_frames)
                if move["status"] == "running":
                    return control(move["action"], "find the Eon Owl", cue, "Reach the next walking waypoint.",
                                   move["hold_frames"], move["release_frames"],
                                   waypoint=[goal["x"], goal["y"]], motion=move["evidence"])
                if move["status"] != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            live.pop("motor", None)
            if stage == 5:
                waited = live.get("owl_wait", 0)
                if waited >= 120:
                    return blocked("origins_second_owl_did_not_speak")
                hold = min(remaining_frames, 12, 120 - waited)
                live["owl_wait"] = waited + hold
                return control("neutral", "hear the Eon Owl", "Link has reached the Owl's perch.",
                               "Wait for the Owl to start its dialogue.", hold)
        live["stage"] = stage + 1
        live.pop("cursor", None)


KALYXO_RETURN = {"indoors": 0, "area": 0x2A}
SHIELD = 0x7EF35A
SAVED_WORLD = 0x7EF3CA

# The western clearing has roaming enemies. This verified route curves
# farther south than the shortest walk and preserves the earned half-heart.
SWORD_WAYPOINTS = ((208, 1544), (212, 1811), (198, 1816), (192, 1939),
                   (251, 1944), (251, 1932), (347, 1928), (347, 1901),
                   (379, 1896), (379, 1869), (459, 1864), (459, 1907),
                   (524, 1912), (524, 1924), (675, 1928))
SWORD_PICKUP = (("up", 24),)


def origins_sword_return(runtime, state, live, atlas, remaining_frames):
    """Earn the Forest's sword and shield, then wait for the automatic Kalyxo return."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    if (runtime.rom_sha256 not in HARBOR_R7_ROMS or not runtime.u8(MOON_PEARL)
            or not runtime.u8(OWL_FLAGS) & 2 or state["game_state"] != 2):
        return blocked("origins_sword_progression_changed") if "stage" in live else None
    if "stage" not in live:
        if (runtime.u8(SWORD) or not settled(state) or not matches_scope(state, SOUTHWEST_OWL)
                or not near(state, (244, 1351), 32)):
            return None
        live["stage"] = 0
    if remaining_frames <= 0:
        return None
    dialogue = route_dialogue(state, live, remaining_frames, "read the sword and shield message")
    if dialogue is not None:
        return dialogue
    if state["module"] not in (0x08, 0x09, 0x0F, 0x10):
        return blocked("origins_sword_left_overworld")

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        if stage == 0 and settled(state) and matches_scope(state, FOREST):
            live["stage"] = 1
            for key in ("path", "cursor", "motor"):
                live.pop(key, None)
            continue
        scope = SOUTHWEST_OWL if stage == 0 else FOREST
        if settled(state) and not matches_scope(state, scope):
            if stage != 2 or not matches_scope(state, KALYXO_RETURN):
                return blocked("origins_sword_left_expected_area")
        if stage in (0, 1):
            if stage == 0:
                if "path" not in live:
                    seam = atlas.seam_goal(state, 0x58)
                    path = atlas.waypoints(state, seam, max_nodes=48000) if seam else None
                    if path is None:
                        return blocked("origins_sword_no_forest_route")
                    live["path"] = path
                goals = live["path"]
            else:
                goals = [{"kind": "waypoint", "x": x, "y": y, "tolerance": 4, "scope": FOREST}
                         for x, y in SWORD_WAYPOINTS]
                goals.append({"kind": "waypoint", "x": 684, "y": 1928,
                              "tolerance": 1, "scope": FOREST})
            if cursor < len(goals):
                goal = goals[cursor]
                move = choose_action(runtime, goal, live.setdefault("motor", {}),
                                     remaining_frames=remaining_frames)
                if move["status"] == "running":
                    return control(move["action"], "approach the Forest sword",
                                   "Follow the western and southern forest paths.",
                                   "Reach the next waypoint.", move["hold_frames"],
                                   move["release_frames"], waypoint=[goal["x"], goal["y"]],
                                   motion=move["evidence"])
                if move["status"] != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            live.pop("motor", None)
            if stage == 0:
                spent = live.get("forest_seam_frames", 0)
                if spent >= 180:
                    return blocked("origins_sword_forest_seam_did_not_load")
                hold = min(16, remaining_frames, 180 - spent)
                live["forest_seam_frames"] = spent + hold
                return control("down" if settled(state) else "neutral", "approach the Forest sword",
                               "Continue south into the forest.", "Enter the Forest of Dreams.", hold)
        else:
            if cursor == 0:
                return timed_pulse(live, SWORD_PICKUP, remaining_frames, "collect the sword and shield",
                                   "Walk north into the sword pickup.", "Obtain the sword and shield.")
            if not runtime.u8(SWORD) or not runtime.u8(SHIELD):
                return blocked("origins_sword_pickup_or_shield_missing")
            if (settled(state) and matches_scope(state, KALYXO_RETURN)
                    and near(state, (1328, 2755), 8) and runtime.u8(SAVED_WORLD) == 0):
                live["complete"] = True
                return None
            waited = live.get("warp_frames", 0)
            if waited >= 1600:
                return blocked("origins_sword_warp_did_not_settle")
            hold = min(16, remaining_frames, 1600 - waited)
            live["warp_frames"] = waited + hold
            return control("neutral", "observe the return to Kalyxo",
                           "The sword scene is carrying Link back to Kalyxo.",
                           "Settle outdoors with the sword and shield.", hold)
        live["stage"] = stage + 1
        live.pop("cursor", None)


# Since 2026-11-29 the Moon Pearl is in Girl Maku's room $014C. Builds opted in
# through OOS_CAMPAIGN_HARBOR_ROMS take this path; the pinned harbor ROMs keep
# the $005 chest above. Leaving $014C by its north mouth lands in forest $60.
GIRL_MAKU_PEARL_ROMS = EXTRA_HARBOR_ROMS
GIRL_MAKU = {"indoors": 0, "area": 0x5A}
MAKU_ROOM = {"indoors": 1, "room": 0x14C}
MAKU_SEAMS = ((ABYSS, 0x51), (MINISH_BRIDGE, 0x58), (FOREST, 0x62), ({"indoors": 0, "area": 0x62}, 0x5A))
# $62 (2..3,7) are bushes on the only walk from its west entrance to $5A.
BUSH_62 = (1056, 2120)
BUSH_PAST_Y = 2168  # Link's top below the bush row (tile y 7)
STAIR_POINTS = ((0x510, 0x65C), (0x510, 0x656))
MOUTH_POINTS = ((0x18D8, 0x2960), (0x18D8, 0x2942), (0x18E8, 0x2942))
STAIR_UP = (("up", 60), ("neutral", 120))
CHEST_OPEN = (("up", 90), ("neutral", 4), ("a", 4), ("neutral", 120))
MOUTH_UP = (("up", 60), ("neutral", 160))
BUSH_STAGE = 10
BUSH_PROBE = (("down", 40), ("neutral", 8), ("a", 4), ("neutral", 30), ("down", 40), ("neutral", 8))


def girl_maku_pearl(runtime, state, live, atlas, remaining_frames):
    """From the post-Owl pyramid, walk to Girl Maku, take the Pearl and leave by the north mouth."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    if runtime.rom_sha256 not in GIRL_MAKU_PEARL_ROMS or not runtime.u8(OWL_FLAGS) & 1:
        return blocked("maku_pearl_progression_changed") if "stage" in live else None
    if "stage" not in live:
        if runtime.u8(MOON_PEARL) or not settled(state):
            return None
        # A resumed checkpoint can start partway along the route.
        if matches_scope(state, ABYSS) and (near(state, (704, 496), 24) or near(state, (744, 536), 24)):
            live["stage"] = 0
            live["cursor"] = 0 if state["y"] < 516 else 1
        elif matches_scope(state, {"indoors": 0, "area": 0x62}):
            live["stage"] = 2 + len(MAKU_SEAMS) - 1
        elif matches_scope(state, GIRL_MAKU):
            live["stage"] = 6
        elif matches_scope(state, MAKU_ROOM):
            live["stage"] = 7
        else:
            return None
    if remaining_frames <= 0:
        return None
    dialogue = route_dialogue(state, live, remaining_frames, "seek Girl Maku")
    if dialogue is not None:
        return dialogue
    if state["module"] in (0x12, 0x1B):
        return blocked("maku_pearl_game_over")

    def walk(goal, cue):
        move = choose_action(runtime, goal, live.setdefault("motor", {}), remaining_frames=remaining_frames)
        if move["status"] == "running":
            return control(move["action"], "seek the Moon Pearl", cue, "Reach the next waypoint.",
                           move["hold_frames"], move["release_frames"],
                           waypoint=[goal["x"], goal["y"]], motion=move["evidence"])
        return move

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        if stage == 0:  # pyramid stairs
            if cursor < len(PYRAMID_POINTS):
                x, y = PYRAMID_POINTS[cursor]
                move = walk({"kind": "waypoint", "x": x, "y": y, "tolerance": 4, "scope": ABYSS},
                            "Follow the pyramid stairs down.")
                if move.get("status") != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
        elif stage == 1:
            if cursor < len(DESCENT):
                return timed_pulse(live, DESCENT, remaining_frames, "seek the Moon Pearl",
                                   "Descend the pyramid's lower stairs.", "Reach the lower path.")
            if not settled(state) or not near(state, (743, 600), 6):
                return blocked("maku_pearl_pyramid_landing_missing")
        elif 2 <= stage < 2 + len(MAKU_SEAMS):
            scope, destination = MAKU_SEAMS[stage - 2]
            if settled(state) and not state["indoors"] and state["area"] == destination and "path" in live:
                live.pop("path")  # crossed the seam during the walk
                live["stage"] = stage + 1
                for key in ("cursor", "motor"):
                    live.pop(key, None)
                continue
            if (settled(state) and not matches_scope(state, scope)
                    and (state["indoors"] or state["area"] != destination)):
                return blocked(f"maku_pearl_left_expected_area_{state['area']:02x}")
            if "path" not in live:
                seam = atlas.seam_goal(state, destination) if settled(state) else None
                path = atlas.waypoints(state, seam, max_nodes=48000) if seam else None
                if path is None:
                    if destination == 0x5A and live.get("bush_passed"):
                        return blocked("maku_pearl_no_walk_to_5a_after_bushes")
                    if destination == 0x5A:
                        live["stage"] = BUSH_STAGE
                        live.pop("cursor", None)
                        live.pop("motor", None)
                        continue
                    if not settled(state):
                        return control("neutral", "seek the Moon Pearl", "The screen is changing.",
                                       "Wait for control.", 12)
                    return blocked(f"maku_pearl_no_walk_to_{destination:02x}")
                live["path"] = path + [seam]
            goals = live["path"]
            if cursor < len(goals):
                move = walk(goals[cursor], f"Walk toward area ${destination:02X}.")
                if move.get("status") != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            live.pop("path", None)
        elif stage == BUSH_STAGE:
            # Static terrain says only liftable bushes separate $62's west half from $5A.
            if cursor == 0:
                move = walk({"kind": "waypoint", "x": BUSH_62[0], "y": BUSH_62[1], "tolerance": 4,
                             "scope": {"indoors": 0, "area": 0x62}}, "Walk to the bushes south of the west entrance.")
                if move.get("status") != "reached":
                    return move
                live["cursor"] = 1
                continue
            if cursor - 1 < len(BUSH_PROBE):
                live["cursor"] = cursor - 1
                pick = timed_pulse(live, BUSH_PROBE, remaining_frames, "seek the Moon Pearl",
                                   "Try to pass or lift the bushes.", "Get south of the bushes.")
                live["cursor"] += 1
                return pick
            if state["y"] < BUSH_PAST_Y:
                return blocked("maku_pearl_bushes_block_62_west")
            live["stage"], live["bush_passed"] = 2 + len(MAKU_SEAMS) - 1, True
            for key in ("cursor", "path", "motor"):
                live.pop(key, None)
            continue
        elif stage == 6:  # $5A stair
            if cursor < len(STAIR_POINTS):
                x, y = STAIR_POINTS[cursor]
                move = walk({"kind": "waypoint", "x": x, "y": y, "tolerance": 2, "scope": GIRL_MAKU},
                            "Line up with Girl Maku's right-hand stair.")
                if move.get("status") != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            if cursor - len(STAIR_POINTS) < len(STAIR_UP):
                live["cursor"] = cursor - len(STAIR_POINTS)
                pick = timed_pulse(live, STAIR_UP, remaining_frames, "seek the Moon Pearl",
                                   "Walk up into the stair.", "Enter Girl Maku.")
                live["cursor"] += len(STAIR_POINTS)
                return pick
            if not settled(state) or not matches_scope(state, MAKU_ROOM):
                return blocked("maku_pearl_stair_did_not_enter_014c")
        elif stage == 7:  # chest
            if cursor < len(CHEST_OPEN):
                return timed_pulse(live, CHEST_OPEN, remaining_frames, "seek the Moon Pearl",
                                   "Open the chest ahead.", "Receive the Moon Pearl.")
            if not runtime.u8(MOON_PEARL):
                return blocked("maku_pearl_chest_did_not_award_pearl")
            if not settled(state):
                return control("a", "seek the Moon Pearl", "The item message is open.",
                               "Close the message.", 4, 16)
        elif stage == 8:  # north mouth
            if cursor < len(MOUTH_POINTS):
                x, y = MOUTH_POINTS[cursor]
                move = walk({"kind": "waypoint", "x": x, "y": y, "tolerance": 2, "scope": MAKU_ROOM},
                            "Walk around the chest to the opened north mouth.")
                if move.get("status") != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            if cursor - len(MOUTH_POINTS) < len(MOUTH_UP):
                live["cursor"] = cursor - len(MOUTH_POINTS)
                pick = timed_pulse(live, MOUTH_UP, remaining_frames, "seek the Moon Pearl",
                                   "Leave by the north mouth.", "Reach the Forest of Dreams.")
                live["cursor"] += len(MOUTH_POINTS)
                return pick
            if not settled(state) or not matches_scope(state, FOREST):
                return blocked("maku_pearl_mouth_did_not_reach_forest")
            live["complete"] = True
            return None
        live["stage"] = stage + 1
        for key in ("cursor", "path", "motor"):
            live.pop(key, None)
