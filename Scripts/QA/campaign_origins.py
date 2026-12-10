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
        if runtime.rom_sha256 in GIRL_MAKU_PEARL_ROMS:
            # The forest was re-routed with the $014C Pearl; walk north to the Owl on $50.
            live["stage"] = OWL_FROM_MAKU
        elif near(state, (847, 1544), 12):
            live["stage"] = 0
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


def seam_path(atlas, state, destination):
    """Seam goal plus walking waypoints; retry from nearby poses when the 8 px lattice misses."""
    for dx, dy in ((0, 0), (0, -6), (0, 6), (-6, 0), (6, 0), (0, -3), (0, 3), (-3, 0), (3, 0)):
        probe = {**state, "x": state["x"] + dx, "y": state["y"] + dy}
        seam = atlas.seam_goal(probe, destination)
        path = atlas.waypoints(probe, seam, max_nodes=48000) if seam else None
        if path is not None:
            lead = [] if not (dx or dy) else [{"kind": "waypoint", "x": probe["x"], "y": probe["y"],
                                               "tolerance": 2, "scope": seam["scope"]}]
            return lead + path + [seam]
    return None


# Since 2026-11-29 the Moon Pearl is in Girl Maku's room $014C. Builds opted in
# through OOS_CAMPAIGN_HARBOR_ROMS take this path; the pinned harbor ROMs keep
# the $005 chest above. Leaving $014C by its north mouth lands in forest $60.
FRESH_G_PEARL_SHA = "99fce6a18b87279184e0c5418c60332513c9bdda655629427c73cf03d2c8ee33"
GIRL_MAKU_PEARL_ROMS = EXTRA_HARBOR_ROMS | {FRESH_G_PEARL_SHA}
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


# Frame-bounded controller segments from Fresh File G's ordinary route. Each
# segment starts at an observed pose. Omit the failed northern wall probes
# between frames 39904 and 40318; line up with the recorded east-margin pivot.
GIRL_MAKU_BUSH_PIVOTS = (
    ((1040, 2106), (("down", 8), ("neutral", 2), ("right", 8), ("neutral", 2), *BUSH_PROBE)),
    ((1056, 2233), (("down", 48), ("right", 71), ("down", 56), ("right", 56), ("up", 10))),
    ((1168, 2314), (("left", 11), ("down", 47), ("right", 64), ("up", 56))),
    ((1242, 2312), (("right", 16), ("up", 62))),
    ((1264, 2264), (("left", 16), ("up", 240), ("neutral", 210))),
)


def fresh_g_bush_route(state, live, capacity, walk):
    """Walk the measured $62 corridor; advance only after an observed pivot."""
    scope = {"indoors": 0, "area": 0x62}
    travel = live.get("east_margin")
    if travel is None:
        if not matches_scope(state, scope) or not settled(state):
            return None
        start = next((i for i, (point, _) in enumerate(GIRL_MAKU_BUSH_PIVOTS)
                      if near(state, point, 8)), None)
        if start is None:
            return None
        travel = live["east_margin"] = {"stage": start}

    if settled(state) and not matches_scope(state, scope):
        if travel["stage"] >= len(GIRL_MAKU_BUSH_PIVOTS) - 1 and matches_scope(state, GIRL_MAKU):
            return {"status": "reached"}
        return {"status": "blocked", "reason": "maku_pearl_east_margin_unexpected_area"}

    while travel["stage"] < len(GIRL_MAKU_BUSH_PIVOTS):
        leg = travel["stage"]
        point, sequence = GIRL_MAKU_BUSH_PIVOTS[leg]
        if not travel.get("aligned"):
            if not matches_scope(state, scope) or not settled(state) or not near(state, point, 12):
                return {"status": "blocked", "reason": "maku_pearl_east_margin_pivot_unobserved"}
            if not near(state, point, 1):
                pick = walk({"kind": "waypoint", "x": point[0], "y": point[1], "tolerance": 1, "scope": scope},
                            "Align with the gap beside the bushes.")
                if pick.get("status") != "reached":
                    return pick
            travel["aligned"] = True
        if travel.get("cursor", 0) < len(sequence):
            return timed_pulse(travel, sequence, capacity, "seek the Moon Pearl",
                               "Take the southern gap and the east side of the northern bushes.",
                               "Observe the next recorded pivot or the Girl Maku area.")
        travel.clear()
        travel["stage"] = leg + 1
    if matches_scope(state, GIRL_MAKU) and settled(state):
        return {"status": "reached"}
    return {"status": "blocked", "reason": "maku_pearl_east_margin_crossing_unobserved"}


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
            if destination == 0x5A and runtime.rom_sha256 == FRESH_G_PEARL_SHA:
                crossing = fresh_g_bush_route(state, live, remaining_frames, walk)
                if crossing is not None:
                    if crossing.get("status") != "reached":
                        return crossing
                    live["stage"] = stage + 1
                    for key in ("cursor", "path", "motor", "east_margin"):
                        live.pop(key, None)
                    continue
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
            if settled(state) and matches_scope(state, FOREST):
                # A series that stops at forest-of-dreams resumes here with the
                # $014C motor still saved; the forest arrival already ends the stage.
                live["complete"] = True
                live.pop("motor", None)
                return None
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


# Wave 4 forest (2026-11-29): the sword sits in the centre, reached as Minish
# over a small bridge after standing still on the DW stump (20..21,15).
STUMP_WEST = (0x14A, 0x708)
MINISH_BRIDGE_POINTS = ((0x14A, 0x700), (0x1E0, 0x70E))
# The bridge admits tiny Link only within a few pixels of y=$718 and then snaps him to it.
BRIDGE_CROSS = (("right", 30), ("down", 8), ("right", 160), ("neutral", 8))
SWORD_POINTS = ((0x280, 0x768), (0x2AA, 0x76C))
LEDGE_POINTS = ((0x2DC, 0x780), (0x2B0, 0x780))
LEDGE_FOOT_Y = 0x7B0


def forest_sword_minish(runtime, state, live, atlas, remaining_frames):
    """After the $50 Owl: shrink on the stump, cross the Minish bridge, take the sword, grow, drop the ledge."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    if (runtime.rom_sha256 not in GIRL_MAKU_PEARL_ROMS or not runtime.u8(MOON_PEARL)
            or not runtime.u8(OWL_FLAGS) & 2):
        return blocked("forest_sword_progression_changed") if "stage" in live else None
    if "stage" not in live:
        if runtime.u8(SWORD) or not settled(state):
            return None
        if matches_scope(state, SOUTHWEST_OWL):
            live["stage"] = 0
        elif matches_scope(state, FOREST):
            live["stage"] = 1
        else:
            return None
    if remaining_frames <= 0:
        return None
    dialogue = route_dialogue(state, live, remaining_frames, "read the sword and shield message")
    if dialogue is not None:
        return dialogue

    def walk(goal, cue):
        move = choose_action(runtime, goal, live.setdefault("motor", {}), remaining_frames=remaining_frames)
        if move["status"] == "running":
            return control(move["action"], "approach the Forest sword", cue, "Reach the next waypoint.",
                           move["hold_frames"], move["release_frames"],
                           waypoint=[goal["x"], goal["y"]], motion=move["evidence"])
        return move

    def hold(button, budget_key, limit, cue, expectation, frames=4):
        spent = live.get(budget_key, 0)
        if spent >= limit:
            return None
        frames = min(frames, remaining_frames, limit - spent)
        live[budget_key] = spent + frames
        return control(button, "approach the Forest sword", cue, expectation, frames, 0)

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        if stage == 0:  # $50 -> south into the forest
            if settled(state) and matches_scope(state, FOREST):
                live["stage"] = 1
                for key in ("cursor", "path", "motor"):
                    live.pop(key, None)
                continue
            if "path" not in live:
                door = {"kind": "waypoint", "x": 0x110, "y": 0x568, "tolerance": 3, "scope": SOUTHWEST_OWL}
                path = atlas.waypoints(state, {**door, "tolerance": 8}, max_nodes=48000)
                if path is None:
                    return blocked("forest_sword_no_walk_to_58_seam")
                live["path"] = path + [door, {"kind": "transition", "x": 0x110, "y": 0x568, "tolerance": 4,
                                              "direction": "down", "scope": SOUTHWEST_OWL, "destination": FOREST}]
            goals = live["path"]
            if cursor >= len(goals):
                return blocked("forest_sword_seam_to_58_incomplete")
            move = walk(goals[cursor], "Walk south into the forest.")
            if move.get("status") != "reached":
                return move
            live["cursor"] = cursor + 1
            continue
        if stage == 1:  # stump
            if runtime.u8(FORM) == MINISH and settled(state):
                live["stage"] = 2
                for key in ("cursor", "path", "motor"):
                    live.pop(key, None)
                continue
            if "path" not in live:
                stump = {"kind": "waypoint", "x": STUMP_WEST[0], "y": STUMP_WEST[1], "tolerance": 3, "scope": FOREST}
                path = atlas.waypoints(state, {**stump, "tolerance": 8}, max_nodes=48000)
                if path is None:
                    return blocked("forest_sword_no_walk_to_stump")
                live["path"] = path + [stump]
            goals = live["path"]
            if cursor < len(goals):
                move = walk(goals[cursor], "Walk onto the hollow stump.")
                if move.get("status") != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            pick = (hold("neutral", "stump_wait", 120, "Stand still on the stump.", "Shrink to Minish.", 12)
                    or hold("up", "stump_up", 80, "Step up onto the stump.", "Shrink to Minish.", 2))
            return pick or blocked("forest_sword_stump_did_not_shrink")
        if stage == 2:  # Minish bridge
            if runtime.u8(FORM) != MINISH and settled(state):
                return blocked("forest_sword_lost_minish_form")
            walked = len(MINISH_BRIDGE_POINTS)
            if cursor < walked:
                x, y = MINISH_BRIDGE_POINTS[cursor]
                move = walk({"kind": "waypoint", "x": x, "y": y, "tolerance": 3, "scope": FOREST},
                            "Walk to the small bridge while tiny.")
                if move.get("status") != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            if cursor - walked < len(BRIDGE_CROSS):
                live["cursor"] = cursor - walked
                pick = timed_pulse(live, BRIDGE_CROSS, remaining_frames, "approach the Forest sword",
                                   "Cross the small bridge while tiny.", "Reach the east bank.")
                live["cursor"] += walked
                return pick
            if state["x"] < 0x270:
                return blocked("forest_sword_minish_bridge_did_not_cross")
            index = cursor - walked - len(BRIDGE_CROSS)
            if index < len(SWORD_POINTS):
                x, y = SWORD_POINTS[index]
                # Minish steps overshoot a 3 px box near the east stump; stage 4
                # lines up the stump row with 1-frame pulses, so 6 px is enough.
                tolerance = 6 if index == len(SWORD_POINTS) - 1 else 3
                move = walk({"kind": "waypoint", "x": x, "y": y, "tolerance": tolerance, "scope": FOREST},
                            "Walk to the sword.")
                if move.get("status") != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
        elif stage == 3:  # sword
            if not runtime.u8(SWORD):
                return (hold("right", "sword_push", 160, "Walk into the sword.", "Pick up the sword and shield.", 8)
                        or blocked("forest_sword_pickup_missing"))
            if not settled(state):
                return hold("neutral", "sword_settle", 600, "The pickup is playing.", "Regain control.", 12) \
                    or blocked("forest_sword_pickup_did_not_settle")
            # The item-raise pose reads as settled ~80 frames before its message opens.
            pick = hold("neutral", "sword_after", 240, "The pickup is playing.", "Regain control.", 12)
            if pick:
                return pick
        elif stage == 4:  # grow on the east stump
            # The rim hop onto the stump only fires near y $76C; the 3 px sword
            # waypoint tolerance can leave Link at $76F, where he slides under it.
            if (runtime.u8(FORM) == MINISH and settled(state) and state["x"] < 0x2C0
                    and abs(state["y"] - SWORD_POINTS[-1][1]) > 1):
                tries = live.get("grow_align", 0)
                if tries >= 12:
                    return blocked("forest_sword_east_stump_alignment_failed")
                live["grow_align"] = tries + 1
                # A 1-frame tap does not move Minish Link; 2 frames move ~2-3 px.
                gap = abs(state["y"] - SWORD_POINTS[-1][1])
                return control("up" if state["y"] > SWORD_POINTS[-1][1] else "down",
                               "approach the Forest sword", "Line up with the east stump.",
                               "Reach the stump's row.", 2 if gap >= 2 else 1, 2)
            if runtime.u8(FORM) != ABYSS_FORM or not settled(state):
                return (hold("right", "grow_push", 160, "Step onto the east stump.", "Grow back.", 2)
                        or hold("neutral", "grow_wait", 240, "Stand still on the stump.", "Grow back.", 12)
                        or blocked("forest_sword_east_stump_did_not_grow"))
        elif stage == 5:  # ledge
            if cursor < len(LEDGE_POINTS):
                x, y = LEDGE_POINTS[cursor]
                move = walk({"kind": "waypoint", "x": x, "y": y, "tolerance": 3, "scope": FOREST},
                            "Walk to the ledge above the east road.")
                if move.get("status") != "reached":
                    return move
                live["cursor"] = cursor + 1
                continue
            if state["y"] < LEDGE_FOOT_Y or not settled(state):
                return (hold("down", "ledge_push", 180, "Jump down the ledge.", "Land on the east road.", 8)
                        or blocked("forest_sword_ledge_drop_missing"))
            live["complete"] = True
            return None
        live["stage"] = stage + 1
        for key in ("cursor", "path", "motor"):
            live.pop(key, None)


# With the sword, the $62 bushes can be cut; Girl Maku sends Link home after msg $0233.
MAKU_TALK = (1272, 1612)
# Link must be flush against the bush (pushed down) for the swing to reach it.
CUT_BUSHES = (("down", 20), ("neutral", 4), ("b", 2), ("neutral", 30), ("down", 50), ("neutral", 8))
RETURN_HOME = {"indoors": 0, "area": 0x80}


def maku_return_home(runtime, state, live, atlas, remaining_frames):
    """With the sword, walk back to Girl Maku on $5A and let her send Link home."""
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    if (runtime.rom_sha256 not in GIRL_MAKU_PEARL_ROMS or not runtime.u8(MOON_PEARL)
            or not runtime.u8(SWORD)):
        return blocked("maku_return_progression_changed") if "stage" in live else None
    if "stage" not in live:
        if not settled(state) or runtime.u8(SAVED_WORLD) != 0x40:
            return None
        if matches_scope(state, FOREST):
            live["stage"] = 0
        elif matches_scope(state, {"indoors": 0, "area": 0x62}):
            live["stage"] = 1
        elif matches_scope(state, GIRL_MAKU):
            live["stage"] = 2
        else:
            return None
    if remaining_frames <= 0:
        return None
    if live.get("stage") == 3:
        if settled(state) and runtime.u8(SAVED_WORLD) == 0:
            live["complete"] = True
            return None
        spent = live.get("home_frames", 0)
        if spent >= 2400:
            return blocked("maku_return_did_not_reach_home")
        if state["msg_sub"]:
            return control("a", "return home", "Girl Maku is speaking.", "Advance her message.", 4, 16)
        live["home_frames"] = spent + 16
        return control("neutral", "return home", "Girl Maku is sending Link home.", "Arrive in the grove.", 16)
    dialogue = route_dialogue(state, live, remaining_frames, "talk to Girl Maku")
    if dialogue is not None:
        return dialogue

    def walk(goal, cue):
        move = choose_action(runtime, goal, live.setdefault("motor", {}), remaining_frames=remaining_frames)
        if move["status"] == "running":
            return control(move["action"], "return to Girl Maku", cue, "Reach the next waypoint.",
                           move["hold_frames"], move["release_frames"],
                           waypoint=[goal["x"], goal["y"]], motion=move["evidence"])
        return move

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        scope, destination = ((FOREST, 0x62), ({"indoors": 0, "area": 0x62}, 0x5A), (GIRL_MAKU, None))[stage]
        if destination is not None:
            if settled(state) and not state["indoors"] and state["area"] == destination:
                live["stage"] = stage + 1
                for key in ("cursor", "path", "motor", "cut"):
                    live.pop(key, None)
                continue
            if "path" not in live:
                path = seam_path(atlas, state, destination) if settled(state) else None
                if path is None and destination == 0x5A and not live.get("cut_done"):
                    # Bushes south of the west entrance: face them and swing.
                    if cursor == 0:
                        move = walk({"kind": "waypoint", "x": BUSH_62[0], "y": BUSH_62[1], "tolerance": 4,
                                     "scope": scope}, "Walk to the bushes south of the west entrance.")
                        if move.get("status") != "reached":
                            return move
                        live["cursor"] = cursor = 1
                    if cursor - 1 < len(CUT_BUSHES):
                        live["cursor"] = cursor - 1
                        pick = timed_pulse(live, CUT_BUSHES, remaining_frames, "return to Girl Maku",
                                           "Cut the bushes with the sword.", "Clear the path south.")
                        live["cursor"] += 1
                        return pick
                    live["cut_done"] = True
                    live.pop("cursor", None)
                    continue
                if path is None:
                    if state["y"] < BUSH_PAST_Y and destination == 0x5A:
                        return blocked("maku_return_bushes_still_block_62")
                    return blocked(f"maku_return_no_walk_to_{destination:02x}")
                live["path"] = path
                live["cursor"] = cursor = 0
            goals = live["path"]
            if cursor >= len(goals):
                return blocked(f"maku_return_seam_to_{destination:02x}_incomplete")
            move = walk(goals[cursor], f"Walk toward area ${destination:02X}.")
            if move.get("status") != "reached":
                return move
            live["cursor"] = cursor + 1
            continue
        # $5A: talk from below, left of the stair.
        if "path" not in live:
            talk = {"kind": "waypoint", "x": MAKU_TALK[0], "y": MAKU_TALK[1], "tolerance": 3, "scope": GIRL_MAKU}
            path = atlas.waypoints(state, {**talk, "tolerance": 8}, max_nodes=48000)
            if path is None:
                return blocked("maku_return_no_walk_to_girl_maku")
            live["path"] = path + [talk]
        goals = live["path"]
        if cursor < len(goals):
            move = walk(goals[cursor], "Walk up to Girl Maku.")
            if move.get("status") != "reached":
                return move
            live["cursor"] = cursor + 1
            continue
        taps = live.get("talk_taps", 0)
        if taps >= 6:
            return blocked("maku_return_girl_maku_did_not_speak")
        live["talk_taps"] = taps + 1
        if taps:
            live["stage"] = 3  # the next observation shows dialogue or the warp
        return control("up" if not taps else "a", "talk to Girl Maku", "Face Girl Maku.",
                       "Open her message.", 8 if not taps else 4, 12)
