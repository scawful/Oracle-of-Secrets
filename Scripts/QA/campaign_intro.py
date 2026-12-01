"""Bounded controller policy for the intro's village-hole ledge.

The ordinary movement policy samples short bursts to detect collision. The
village ledge needs a sustained Down input before Link starts a visible jump.
This helper does not alter game or save memory.
"""
from __future__ import annotations

import os

from campaign_motor import choose_action
from lakesnes_gauntlet import SRAM_FOLLOWER_ID

B68_SHA256 = "9d3dc56473a15a223cea86b4318fc4640e59288b85abf8f23da5f9dcb034584e"
B72_SHA256 = "1205beaa7392d7c4b3777632235e5c7ce34d2ad57900aeb1ec791f535a257fc8"
HARBOR_R7_SHA256 = "a6a7f22585d15006104d7201f41b9197216e0e36fe38e2005bc8cd86fc19d4d9"
HARBOR_MAKU_SHA256 = "fc242b826243749e067b6d816035d197c22f1ee5dc3f8d0a84ef5d987162245d"
# A newer build with the same harbor layout opts in by SHA-256 (comma list).
# The route data stays measured against the published harbor rooms.
EXTRA_HARBOR_ROMS = frozenset(h.strip().lower() for h in
                              os.environ.get("OOS_CAMPAIGN_HARBOR_ROMS", "").split(",") if h.strip())
HARBOR_R7_ROMS = frozenset((HARBOR_R7_SHA256, HARBOR_MAKU_SHA256)) | EXTRA_HARBOR_ROMS
# Maku-era routes (woods, grotto, respawn) accept the same opt-in builds.
HARBOR_MAKU_ROMS = frozenset((HARBOR_MAKU_SHA256,)) | EXTRA_HARBOR_ROMS
DOCKS_ROUTE_ROMS = HARBOR_R7_ROMS | {B72_SHA256}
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
WEST_ROOM = 0xFD
DOCKS = 0x30
UPPER_CABIN = 0xE9
LINK_STATE = 0x7E005D

# Observed b72 controller routes. The first room has an open west edge.
# The south doorway in that same room leads back to the village.
WEST_PASSAGE = ((7584, 8060), (7584, 7840), (7584, 7812), (7392, 7804),
                (7330, 7817), (7270, 7817), (7268, 7752), (7200, 7752), (7175, 7752))
DOCKS_PASSAGE = ((6960, 7760), (6920, 7800), (6880, 7840), (6800, 7840),
                 (6790, 7920), (6800, 7950), (6978, 7950), (6992, 8000),
                 (6992, 8040), (6900, 8032), (6900, 8076), (6772, 8076), (6768, 8090))


# Room $FD bench layout (bench at tile row 51, columns 38-43): measured legs
# from the bench's east side to the south exit gap between the torches.
FD_BENCH_TILE = 0x7F2000 + 51 * 64 + 40
FD_BENCH_LEGS = (("down", "y", 8064), ("left", "x", 6936), ("down", "y", 8096), ("left", "x", 6816),
                 ("up", "y", 8072), ("left", "x", 6780))


def fd_bench_layout(runtime) -> bool:
    return runtime.u8(FD_BENCH_TILE) == 0x02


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


def docks_passage(runtime, state, live, remaining_frames):
    """Walk both rooms from the earned hole landing, through normal collisions."""
    if state["msg_sub"] or remaining_frames <= 0:
        return None
    if "leg" not in live:
        if not (state["indoors"] and state["module"] == 7 and state["sub"] == 0 and state["bright_q"] == 15):
            return None
        if state["room"] == HOLE_ROOM and 7536 <= state["x"] <= 7572 and 7988 <= state["y"] <= 8096:
            live["leg"] = HOLE_ROOM
        elif state["room"] == WEST_ROOM and 7000 <= state["x"] <= 7072 and 7728 <= state["y"] <= 7792:
            live["leg"] = WEST_ROOM
        else:
            return None
    room = live["leg"]
    if room == HOLE_ROOM:
        points, tolerance = WEST_PASSAGE, 16
        button, hold, release = "left", 180, 160
        destination = {"module": 7, "indoors": 1, "room": WEST_ROOM}
        cue = "Follow the upper corridor through its open west edge."
    else:
        points, tolerance = DOCKS_PASSAGE, 18
        button, hold, release = "down", 245, 220
        destination = {"module": 9, "indoors": 0, "area": DOCKS}
        cue = "Follow the passage around the ledges to the south cave mouth."
    step = live.get("point", 0)

    def contact(button, skill, expectation, frames, **evidence):
        spent = live.get("contact_frames", 0)
        if spent >= 280:
            return {"status": "blocked", "reason": "harbor_cave_contact_budget"}
        hold = min(remaining_frames, frames, 280 - spent)
        live["contact_frames"] = spent + hold
        return control(button, skill, cue, expectation, hold, **evidence)

    harbor_contact = (runtime.rom_sha256 in HARBOR_R7_ROMS and state["room"] == room
                      and state["module"] == 7 and state["sub"] == 0 and state["bright_q"] == 15)
    while step < len(points):
        if harbor_contact and room == HOLE_ROOM and step == 4:
            # The harbor cartridge needs sustained contact along the pool's north
            # bank. Short bursts let the motor turn south into the water.
            x, y = state["x"], state["y"]
            if x <= 7310:
                live["point"] = step = step + 1
                continue
            contact_y = 7816
            if abs(y - contact_y) > 1:
                action = "up" if y > contact_y else "down"
                frames = min(remaining_frames, 32, max(1, abs(y - contact_y) * 2 // 3))
                return contact(action, "align north bank",
                               "Align with the dry path above the pool.", frames, contact_y=contact_y)
            return contact("left", "cross north bank",
                           "Hold Left across the pool's dry north bank.", 64, contact_y=contact_y)
        if harbor_contact and room == WEST_ROOM and step == 9 and fd_bench_layout(runtime):
            # Newer rooms put a bench north of the lower corridor and torch
            # pedestals beside the exit. Pass west of the bench, run the
            # corridor under the pool, then enter the exit gap from above.
            x, y = state["x"], state["y"]
            leg = live.setdefault("bench_leg", 0)
            while leg < len(FD_BENCH_LEGS):
                press, axis, target = FD_BENCH_LEGS[leg]
                here = x if axis == "x" else y
                remaining = (here - target) if press in ("left", "up") else (target - here)
                if remaining <= 0:
                    leg = live["bench_leg"] = leg + 1
                    continue
                return contact(press, "cave bench detour", "Walk around the bench and torches to the exit.",
                               min(64, max(1, remaining * 2 // 3 + 2)), leg=leg, target=target)
            live["point"] = step = len(points)
            continue
        if harbor_contact and room == WEST_ROOM and step == 9:
            # Move below the enemy before crossing the lower corridor. The
            # older route turns west first and takes contact damage in this ROM.
            x, y = state["x"], state["y"]
            if y < 8093:
                return contact("down", "pass below cave enemy",
                               "Take the lower edge of the corridor before turning west.",
                               min(32, max(1, (8095 - y) * 2 // 3)),
                               contact_y=8094)
            if x > 6769:
                return contact("left", "cross lower cave corridor",
                               "Reach the south exit's column along the lower edge.",
                               min(150, max(1, (x - 6768) * 2 // 3)),
                               contact_x=6768)
            live["point"] = step = len(points)
            continue
        x, y = points[step]
        goal = {"kind": "waypoint", "scope": {"indoors": 1, "room": room},
                "x": x, "y": y, "tolerance": tolerance}
        move = choose_action(runtime, goal, live.setdefault("motor", {}), remaining_frames=remaining_frames)
        if move["status"] == "reached":
            step += 1
            live["point"] = step
            continue
        if move["status"] != "running":
            return move
        return control(move["action"], "village cave passage", cue, "Reach the next position.",
                       move["hold_frames"], move["release_frames"], room=room, waypoint=[x, y])

    spent = live.get("crossing_frames", 0)
    if spent < hold:
        frames = min(hold - spent, remaining_frames)
        live["crossing_frames"] = spent + frames
        return control(button, "cross cave passage", cue, "Cross into the next scene.", frames,
                       destination=destination)
    waited = live.get("settle_frames", 0)
    if waited < release:
        frames = min(release - waited, remaining_frames)
        live["settle_frames"] = waited + frames
        return control("neutral", "settle cave passage", cue, "Wait for the destination to settle.",
                       frames, destination=destination)
    if state["sub"] != 0 or state["bright_q"] != 15 or any(state[k] != v for k, v in destination.items()):
        return {"status": "blocked", "reason": "village_passage_missed_destination"}
    live.clear()
    if room == WEST_ROOM:
        live["complete"] = True
        return None
    live["leg"] = WEST_ROOM
    return docks_passage(runtime, state, live, remaining_frames)


def east_rail(runtime, state: dict, live: dict, remaining_frames: int) -> dict | None:
    """Use the ship's rail and verify the jump and the grounded pier landing."""
    if live.get("complete") or remaining_frames <= 0:
        return None
    on_deck = (runtime.rom_sha256 in DOCKS_ROUTE_ROMS and state["area"] == DOCKS
               and state["room"] == UPPER_CABIN and state["module"] == 9 and not state["indoors"]
               and state["sub"] == 0 and state["bright_q"] == 15 and not state["msg_sub"]
               and state["game_state"] == 0 and runtime.u8(SRAM_FOLLOWER_ID) == 1)
    x, y = state["x"], state["y"]
    if "stage" not in live:
        if not on_deck or abs(x - 696) > 4 or abs(y - 3371) > 4:
            return None
        # The revised rail lines up with the cabin door. The b72 rail needs
        # a horizontal and a vertical alignment before the sustained press.
        live["stage"] = "jump" if runtime.rom_sha256 in HARBOR_R7_ROMS else "x"
    if not on_deck:
        return {"status": "blocked", "reason": "ship_rail_left_expected_scene"}
    if live["stage"] == "x" and abs(724 - x) <= 1:
        live["stage"] = "y"
    if live["stage"] == "y" and abs(3372 - y) <= 1:
        live["stage"] = "jump"

    actor_state = runtime.u8(LINK_STATE)
    if live["stage"] == "jump":
        if actor_state == 0x0C:
            live["saw_jump"] = True
        if live.get("saw_jump") and actor_state == 0 and 744 <= x <= 808 and 3383 <= y <= 3412:
            live["complete"] = True
            live["landing"] = [x, y]
            return control("neutral", "land on the east pier", "Link has landed past the rail.",
                           "Confirm control on the lower pier.", 1, landing=[x, y])
        button, frames = "right", 6
    else:
        axis = live["stage"]
        delta = 724 - x if axis == "x" else 3372 - y
        button = (("right" if delta > 0 else "left") if axis == "x"
                  else ("down" if delta > 0 else "up"))
        frames = min(12, max(1, abs(delta) // 2))
    spent = live.get("frames", 0)
    if spent >= 180:
        return {"status": "blocked", "reason": "ship_rail_landing_unconfirmed"}
    hold = min(frames, remaining_frames, 180 - spent)
    live["frames"] = spent + hold
    return control(button, "jump from the ship rail", "The lower pier is east of the cabin.",
                   "Line up at the opening and hold Right through the jump.", hold,
                   stage=live["stage"], link_state=actor_state, saw_jump=live.get("saw_jump", False))


def village_passage(runtime, *, remaining_frames: int, memory: dict | None = None,
                    through_docks: bool = False) -> dict | None:
    """Return a normal controller action for the observed village-hole route.

    Call before the generic motor at the ledge. Preserve `memory` across
    decisions so a split at a frame budget still continues the ongoing drop.
    """
    if runtime.rom_sha256 != B68_SHA256 and runtime.rom_sha256 not in DOCKS_ROUTE_ROMS:
        return None
    state = runtime.probe()
    live = memory if memory is not None else {}
    if live.get("complete") or state["game_state"] != 0 or runtime.u8(SRAM_FOLLOWER_ID) != 1:
        return None

    if through_docks and runtime.rom_sha256 in DOCKS_ROUTE_ROMS and ("leg" in live or
            state["indoors"] and state["room"] in (HOLE_ROOM, WEST_ROOM) and state["module"] == 7):
        live.pop("drop_frames", None)
        return docks_passage(runtime, state, live, remaining_frames)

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
                   rom_sha256=runtime.rom_sha256)
