"""Controller-only intro crossing from the cave landing to the boat's upper deck."""
from __future__ import annotations

from dataclasses import dataclass

from campaign_intro import B72_SHA256, HARBOR_R7_ROMS, control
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

@dataclass(frozen=True)
class Walk:
    scope: dict
    points: tuple
    tolerance: int
    cue: str


@dataclass(frozen=True)
class Pulse:
    scope: dict
    inputs: tuple
    skill: str
    expectation: str
    destination: dict
    landing: tuple[int, int]
    entrance: int | None = None
    observed_flag: tuple[int, int] | None = None


B72_ROUTE = (
    Walk(DOCKS, PIER_WAYPOINTS, 5, "Follow the south pier to the boat hatch."),
    Pulse(DOCKS, (("down", 12), ("right", 14), ("up", 60), ("neutral", 220)),
          "enter the lower deck", "Reach the hold through the boat hatch.", HOLD, (6008, 5592)),
    Walk(HOLD, HOLD_WAYPOINTS, 8, "Cross the hold and approach the northwest stairs."),
    Pulse(HOLD, (("up", 45), ("neutral", 336)), "climb the spiral staircase",
          "Reach the captain's cabin.", CABIN, (4728, 7220)),
    Pulse(CABIN, (("down", 233), ("neutral", 8), ("right", 190), ("neutral", 40),
                  ("right", 38), ("neutral", 6), ("down", 145), ("neutral", 220)),
          "leave through the cabin door", "Reach the upper east deck.", DOCKS, (696, 3371)),
)
# The redesigned hold lands in the southwest. The cabin's pegs require the
# thrown pot before the south exit opens. The chest sits east of the approach.
IMPROVED_ROUTE = (
    Walk(DOCKS, PIER_WAYPOINTS[:-1], 5, "Follow the south pier to the open boat hatch."),
    Pulse(DOCKS, (("down", 5), ("neutral", 3), ("right", 21), ("neutral", 280)),
          "drop through the boat hatch", "Land on the lower deck rug.", HOLD, (5752, 5512),
          entrance=0x08),
    Pulse(HOLD, (("up", 104), ("neutral", 12), ("up", 68), ("neutral", 12),
                 ("up", 70), ("neutral", 12), ("up", 45), ("neutral", 348)),
          "climb the loft and spiral staircase", "Reach the captain's cabin.",
          CABIN, (4728, 7220)),
    Walk(CABIN, ((4728, 7320), (4704, 7320), (4704, 7390), (4678, 7390), (4678, 7440)),
         4, "Walk left around the chest to the pot west of the pit."),
    Walk(CABIN, ((4680, 7456),), 1, "Line up west of the pot and the crystal switch."),
    Pulse(CABIN, (("right", 6), ("neutral", 4), ("a", 4), ("neutral", 18)),
          "lift the cabin pot", "Pick up the pot facing the crystal switch.", CABIN, (4680, 7456),
          observed_flag=(0x7E0308, 0x80)),
    # A second pot sits east of the lifted one. Step below it, then come
    # back up to the pit's west edge and face east before throwing.
    Pulse(CABIN, (("down", 10), ("right", 40), ("up", 10), ("right", 2),
                  ("neutral", 4), ("a", 4), ("neutral", 100)),
          "throw the pot across the pit", "Lower the blue pegs with the crystal switch.",
          CABIN, (4731, 7456), observed_flag=(0x7EC172, 0x01)),
    Pulse(CABIN, (("down", 230), ("neutral", 240)),
          "leave through the cabin door", "Reach the upper east deck.", DOCKS, (696, 3371)),
)
ROUTES = {B72_SHA256: B72_ROUTE, **dict.fromkeys(HARBOR_R7_ROMS, IMPROVED_ROUTE)}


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

    route = ROUTES.get(runtime.rom_sha256)
    if (route is None or state["game_state"] != 0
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
    if state["module"] not in (0x06, 0x07, 0x08, 0x09, 0x0F, 0x10, 0x11):
        return blocked("harbor_left_gameplay_or_scene_load")

    while True:
        index = live["stage"]
        stage = route[index]
        scope = stage.scope
        if isinstance(stage, Walk):
            if settled(state) and not matches_scope(state, scope):
                return blocked("harbor_left_waypoint_scene")
            cursor = live.get("waypoint", 0)
            if cursor < len(stage.points):
                x, y = stage.points[cursor]
                goal = {"kind": "waypoint", "x": x, "y": y, "tolerance": stage.tolerance, "scope": scope}
                move = choose_action(runtime, goal, live.setdefault("motor", {}),
                                     remaining_frames=remaining_frames)
                if move["status"] == "running":
                    return control(move["action"], "cross the harbor", stage.cue,
                                   "Reach the next waypoint.", move["hold_frames"],
                                   move["release_frames"], waypoint=[x, y], motion=move["evidence"])
                if move["status"] != "reached":
                    return move
                live["waypoint"] = cursor + 1
                continue
            live.pop("waypoint", None)
            live.pop("motor", None)
        else:
            target = stage.destination
            cursor = live.get("pulse", 0)
            pulses = stage.inputs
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
                return control(button, stage.skill, "Follow the measured harbor crossing.",
                               stage.expectation, hold, harbor_stage=index, pulse=cursor,
                               pulse_frames_before=elapsed)
            if not stable or not matches_scope(state, target) or not near(state, stage.landing, 8):
                return blocked("harbor_expected_landing_missing")
            if stage.entrance is not None and runtime.u16(0x7E010E) != stage.entrance:
                return blocked("harbor_expected_entrance_missing")
            if stage.observed_flag is not None:
                address, mask = stage.observed_flag
                if not runtime.u8(address) & mask:
                    return blocked("harbor_expected_interaction_missing")
            live.pop("pulse", None)
            if index == len(route) - 1:
                live["complete"] = True
                return None
        live["stage"] = index + 1
