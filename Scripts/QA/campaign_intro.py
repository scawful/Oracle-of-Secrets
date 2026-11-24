"""Bounded controller policy for the intro's village-hole ledge.

The ordinary movement policy samples short bursts to detect collision. The
village ledge needs a sustained Down input before Link starts a visible jump.
This helper does not alter game or save memory.
"""
from __future__ import annotations

from campaign_motor import choose_action
from lakesnes_gauntlet import SRAM_FOLLOWER_ID

B68_SHA256 = "9d3dc56473a15a223cea86b4318fc4640e59288b85abf8f23da5f9dcb034584e"
B72_SHA256 = "1205beaa7392d7c4b3777632235e5c7ce34d2ad57900aeb1ec791f535a257fc8"
VILLAGE = 0x23
HOLE_ROOM = 0x00FE
HOLE_ENTRANCE = 0x80
LEDGE_X = 2416
LEDGE_Y = 2783
DROP_FRAMES = 328
DROP_LIMIT = 360
CAVE_WAYPOINTS = ((7584, 8060), (7584, 7840), (7512, 7824), (7512, 7910), (7416, 7910))
EXIT_LEDGE_FRAMES = 240
EXIT_SETTLE_LIMIT = 240


def control(action: str, skill: str, cue: str, expectation: str, hold: int,
            release: int = 0, **evidence) -> dict:
    return {"action": action, "skill": skill, "cue": cue, "expectation": expectation,
            "hold_frames": hold, "release_frames": release, "evidence": evidence}


def cave_passage(runtime, state: dict, live: dict, remaining_frames: int) -> dict | None:
    """Continue the measured intraroom staircase and south exit."""
    if "cave_waypoint" not in live:
        if not (state["indoors"] and state["room"] == HOLE_ROOM and state["sub"] == 0
                and 7536 <= state["x"] <= 7572 and 7988 <= state["y"] <= 8096):
            return None
        live["cave_waypoint"] = 0
    if state["msg_sub"]:
        return None
    if "exit_frames" in live:
        if state["sub"] == 0 and state["bright_q"] == 15:
            if not state["indoors"] and state["module"] == 9:
                if state["area"] != VILLAGE:
                    return {"status": "blocked", "reason": "village_cave_exited_to_unexpected_area"}
                live["complete"] = True
                return None
            if state["indoors"] and state["module"] == 7 and state["room"] != HOLE_ROOM:
                return {"status": "blocked", "reason": "village_cave_exited_to_unexpected_room"}
        if remaining_frames <= 0:
            return None
        spent = live["exit_frames"]
        if spent < EXIT_LEDGE_FRAMES:
            hold = min(remaining_frames, EXIT_LEDGE_FRAMES - spent)
            live["exit_frames"] += hold
            return control("down", "cave ledge and exit", "The lower passage opens below this ledge.",
                           "Hold Down across the ledge and reach the cave mouth.", hold,
                           expected_area=VILLAGE, exit_frames_before=spent)
        settled = live.get("exit_settle_frames", 0)
        if settled >= EXIT_SETTLE_LIMIT:
            return {"status": "blocked", "reason": "village_cave_exit_did_not_settle"}
        hold = min(remaining_frames, 24, EXIT_SETTLE_LIMIT - settled)
        live["exit_settle_frames"] = settled + hold
        return control("neutral", "wait for cave exit", "The room exit is changing scenes.",
                       "Let the exterior fade complete.", hold, expected_area=VILLAGE)

    while live["cave_waypoint"] < len(CAVE_WAYPOINTS):
        x, y = CAVE_WAYPOINTS[live["cave_waypoint"]]
        goal = {"kind": "waypoint", "x": x, "y": y, "tolerance": 4,
                "scope": {"indoors": 1, "room": HOLE_ROOM}}
        move = choose_action(runtime, goal, live.setdefault("motor", {}),
                             remaining_frames=remaining_frames)
        if move["status"] == "reached":
            live["cave_waypoint"] += 1
            continue
        if move["status"] != "running":
            return move
        return control(move["action"], "village cave passage",
                       "Follow the stair and walk around the pool to the south ledge.",
                       "Reach the next position in room $FE.", move["hold_frames"],
                       move["release_frames"], waypoint=[x, y], motion=move["evidence"])
    live["exit_frames"] = 0
    return cave_passage(runtime, state, live, remaining_frames)


def village_passage(runtime, *, remaining_frames: int, memory: dict | None = None) -> dict | None:
    """Return a normal controller action for the observed village-hole route.

    Call before the generic motor at the ledge. Preserve `memory` across
    decisions so a split at a frame budget still continues the ongoing drop.
    """
    if runtime.rom_sha256 not in (B68_SHA256, B72_SHA256):
        return None
    state = runtime.probe()
    live = memory if memory is not None else {}
    if live.get("complete") or state["game_state"] != 0 or runtime.u8(SRAM_FOLLOWER_ID) != 1:
        return None

    active = live.get("drop_frames", 0) > 0
    if (state["indoors"] and state["room"] == HOLE_ROOM and state["module"] == 7
            and state["sub"] == 0 and state["bright_q"] == 15):
        live.pop("drop_frames", None)
        if not state["msg_sub"]:
            return cave_passage(runtime, state, live, remaining_frames)
        return None
    if "cave_waypoint" in live:
        return cave_passage(runtime, state, live, remaining_frames)
    if not active and not (
        state["indoors"] == 0 and state["area"] == VILLAGE and state["module"] == 9
        and state["sub"] == 0 and state["bright_q"] == 15 and state["msg_sub"] == 0
        and state["x"] == LEDGE_X and LEDGE_Y - 4 <= state["y"] <= LEDGE_Y
    ):
        return None
    if active and (state["indoors"] and state["room"] != HOLE_ROOM
                   or not state["indoors"] and state["area"] != VILLAGE):
        return {"status": "blocked", "reason": "village_drop_left_expected_route"}
    spent = live.get("drop_frames", 0)
    if spent >= DROP_LIMIT:
        return {"status": "blocked", "reason": "village_drop_did_not_settle"}
    if remaining_frames <= 0:
        return None
    budget = DROP_FRAMES - spent if spent < DROP_FRAMES else DROP_LIMIT - spent
    hold = min(remaining_frames, budget)
    live["drop_frames"] = spent + hold
    return control("down", "village ledge drop",
                   "Link is aligned with the village cliff road above the registered hole.",
                   "Hold Down through the ledge jump and settle in the cave.", hold,
                   entrance=HOLE_ENTRANCE, expected_room=HOLE_ROOM,
                   starting_position=[state["x"], state["y"]], drop_frames_before=spent,
                   rom_sha256=runtime.rom_sha256, qualification="b68 and b72 controller replay")
