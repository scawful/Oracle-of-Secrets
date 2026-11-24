"""Controller-only b72 crossing from the cave landing to the boat's upper deck."""
from __future__ import annotations

from campaign_intro import B72_SHA256, control
from campaign_motor import choose_action, matches_scope, settled
from lakesnes_gauntlet import SRAM_FOLLOWER_ID

DOCKS = {"indoors": 0, "area": 0x30}
HOLD = {"indoors": 1, "room": 0xAB}
CABIN = {"indoors": 1, "room": 0xE9}
PIER_WAYPOINTS = ((552, 3283), (488, 3283), (424, 3283), (416, 3283),
                  (416, 3347), (416, 3411), (416, 3451), (480, 3451),
                  (544, 3451), (608, 3451), (672, 3451), (688, 3451))
HOLD_WAYPOINTS = ((6008, 5504), (5900, 5504), (5800, 5504), (5748, 5504),
                  (5748, 5400), (5748, 5320), (5752, 5200), (5752, 5174))

# The first pulse groups align on the hatch and take the spiral stair.
# The cabin crosses its west-to-east doorway along y7554 before exiting south.
PULSES = {
    1: (("down", 12), ("right", 14), ("up", 60), ("neutral", 220)),
    3: (("up", 45), ("neutral", 336)),
    4: (("down", 233), ("neutral", 8), ("right", 190), ("neutral", 40),
        ("right", 38), ("neutral", 6), ("down", 145), ("neutral", 220)),
}
LANDMARKS = {
    1: (HOLD, (6008, 5592), "enter the lower deck", "Reach the hold through the boat hatch."),
    3: (CABIN, (4728, 7220), "climb the spiral staircase", "Reach the captain's cabin."),
    4: (DOCKS, (696, 3371), "leave through the cabin door", "Reach the upper east deck."),
}
SCOPES = (DOCKS, DOCKS, HOLD, HOLD, CABIN)


def near(state: dict, point: tuple[int, int], tolerance: int) -> bool:
    return max(abs(state["x"] - point[0]), abs(state["y"] - point[1])) <= tolerance


def harbor_passage(runtime, state: dict, live: dict, remaining_frames: int) -> dict | None:
    """Return a director choice or None. Keep `live` in the same checkpoint as the emulator.

    Call before generic overworld navigation at the cave's docks landing.
    Apply the returned hold and release in full. A split budget records the
    elapsed part of each timed pulse and resumes the same button with zero
    release. Completion is an observed upper-deck arrival in `live['complete']`.
    """
    if live.get("complete"):
        return None

    def blocked(reason: str) -> dict:
        return {"status": "blocked", "reason": reason}

    if (runtime.rom_sha256 != B72_SHA256 or state["game_state"] != 0
            or runtime.u8(SRAM_FOLLOWER_ID) != 1):
        if "stage" in live:
            return blocked("harbor_progression_changed")
        return None
    if "stage" not in live:
        if not settled(state) or not matches_scope(state, DOCKS) or not near(state, (552, 3227), 4):
            return None
        live["stage"] = 0
    if remaining_frames <= 0:
        return None
    if state["msg_sub"] or state["module"] == 0x0E:
        return blocked("harbor_dialogue_interrupted")
    if state["module"] not in (0x06, 0x07, 0x08, 0x09, 0x0F, 0x10):
        return blocked("harbor_left_gameplay_or_scene_load")

    while True:
        index = live["stage"]
        scope = SCOPES[index]
        if index in (0, 2):
            if settled(state) and not matches_scope(state, scope):
                return blocked("harbor_left_waypoint_scene")
            points, tolerance, cue = ((PIER_WAYPOINTS, 5, "Follow the south pier to the boat hatch.")
                                      if index == 0 else
                                      (HOLD_WAYPOINTS, 8, "Cross the hold and approach the northwest stairs."))
            cursor = live.get("waypoint", 0)
            if cursor < len(points):
                x, y = points[cursor]
                goal = {"kind": "waypoint", "x": x, "y": y, "tolerance": tolerance, "scope": scope}
                move = choose_action(runtime, goal, live.setdefault("motor", {}),
                                     remaining_frames=remaining_frames)
                if move["status"] == "running":
                    return control(move["action"], "cross the harbor", cue,
                                   "Reach the next waypoint.", move["hold_frames"],
                                   move["release_frames"], waypoint=[x, y], motion=move["evidence"])
                if move["status"] != "reached":
                    return move
                live["waypoint"] = cursor + 1
                continue
            live.pop("waypoint", None)
            live.pop("motor", None)
        else:
            target, point, skill, expectation = LANDMARKS[index]
            cursor = live.get("pulse", 0)
            pulses = PULSES[index]
            stable = settled(state)
            if stable and not (matches_scope(state, scope) or matches_scope(state, target)):
                return blocked("harbor_left_transition_scene")
            if cursor < len(pulses):
                button, frames = pulses[cursor]
                elapsed = live.get("elapsed", 0)
                hold = min(remaining_frames, frames - elapsed)
                if elapsed + hold == frames:
                    live["pulse"] = cursor + 1
                    live.pop("elapsed", None)
                else:
                    live["elapsed"] = elapsed + hold
                return control(button, skill, "Follow the measured harbor crossing.",
                               expectation, hold, harbor_stage=index, pulse=cursor,
                               pulse_frames_before=elapsed)
            if not stable or not matches_scope(state, target) or not near(state, point, 8):
                return blocked("harbor_expected_landing_missing")
            live.pop("pulse", None)
            if index == 4:
                live["complete"] = True
                return None
        live["stage"] = index + 1
