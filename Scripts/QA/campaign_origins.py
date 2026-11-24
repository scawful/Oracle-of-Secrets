"""Informed controller approach to the Shrine of Origins after the Eon Owl."""
from __future__ import annotations

from campaign_intro import HARBOR_R7_SHA256, control
from campaign_motor import choose_action, matches_scope, settled

ABYSS = {"indoors": 0, "area": 0x40}
SHRINE = {"indoors": 1, "room": 0x005}
OWL_FLAGS = 0x7EF3A7
MOON_PEARL = 0x7EF357
ENTRANCE = 0x7E010E
PYRAMID_POINTS = ((704, 536), (736, 536), (736, 592), (744, 592))
DESCENT = (("down", 100), ("neutral", 80))
DOOR = (("up", 55), ("neutral", 256))


def near(state, point, tolerance):
    return max(abs(state["x"] - point[0]), abs(state["y"] - point[1])) <= tolerance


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
                button, frames = sequence[cursor]
                elapsed = live.get("elapsed", 0)
                hold = min(remaining_frames, frames - elapsed)
                if elapsed + hold == frames:
                    live["cursor"] = cursor + 1
                    live.pop("elapsed", None)
                else:
                    live["elapsed"] = elapsed + hold
                cue = "Descend the pyramid's lower stairs." if stage == 1 else "Walk north through the shrine door."
                return control(button, "approach the Shrine of Origins", cue,
                               "Reach the lower path." if stage == 1 else "Enter the shrine.",
                               hold, stage=stage, pulse=cursor, pulse_frames_before=elapsed)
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
