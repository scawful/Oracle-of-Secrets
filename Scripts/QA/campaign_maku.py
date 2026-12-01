"""Informed first visit to the Maku Tree after the Forest sword return."""
from __future__ import annotations

from campaign_intro import HARBOR_R7_ROMS, control
from campaign_motor import choose_action, matches_scope, settled
from campaign_origins import MOON_PEARL, SHIELD, SWORD, near, timed_pulse

MEADOW = {"indoors": 0, "area": 0x2A}
GROVE = {"indoors": 0, "area": 0x80}
MAKU = 0x7EF3D4
STORY = 0x7EF3D6
MAP_ICON = 0x7EF3C7
MAX_HEALTH = 0x7EF36C
HEALTH = 0x7EF36D
BRIEFING_SETTLE_FRAMES = 120
GATE = (("up", 75), ("neutral", 210))
MEADOW_WAYPOINTS = ((1312, 2755, 4), (1312, 2691, 4), (1312, 2664, 4), (1304, 2664, 1))
TEXT_INPUT = (("a", 4), ("neutral", 16))


def maku_briefing(runtime, state, live, remaining_frames):
    """Walk to the first briefing and observe the return of control. Persist `live`."""

    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if live.get("complete"):
        return None
    if (runtime.rom_sha256 not in HARBOR_R7_ROMS or state["game_state"] != 2
            or state["saved_world"] or not all(runtime.u8(addr) for addr in (MOON_PEARL, SWORD, SHIELD))):
        return blocked("maku_briefing_progression_changed") if "stage" in live else None
    met = bool(runtime.u8(MAKU) & 1)
    if "stage" not in live:
        if met or not settled(state):
            return None
        if matches_scope(state, MEADOW) and near(state, (1328, 2755), 12):
            stage = 0
        elif matches_scope(state, GROVE):
            stage = 2  # Girl Maku's return (2026-11-29 builds) lands in the grove itself
        else:
            return None
        live.update(stage=stage, health_before=runtime.u8(HEALTH), max_health_before=runtime.u8(MAX_HEALTH))
    if remaining_frames <= 0:
        return None

    while True:
        stage = live["stage"]
        cursor = live.get("cursor", 0)
        if state["module"] not in (0x09, 0x0B, 0x0E, 0x10):
            return blocked("maku_briefing_left_expected_modules")
        if settled(state) and not matches_scope(state, GROVE if stage == 2 else MEADOW):
            if stage != 1 or not matches_scope(state, GROVE):
                return blocked("maku_briefing_left_expected_area")

        if stage == 0:
            if cursor < len(MEADOW_WAYPOINTS):
                x, y, tolerance = MEADOW_WAYPOINTS[cursor]
                goal = {"kind": "waypoint", "x": x, "y": y, "tolerance": tolerance, "scope": MEADOW}
                pick = choose_action(runtime, goal, live.setdefault("motor", {}),
                                     remaining_frames=remaining_frames)
                if pick["status"] == "running":
                    return control(pick["action"], "approach the Maku Tree",
                                   "Line up with the grove passage.", "Reach the next waypoint.",
                                   pick["hold_frames"], pick["release_frames"], waypoint=[x, y],
                                   motion=pick["evidence"])
                if pick["status"] != "reached":
                    return pick
                live["cursor"] = cursor + 1
                continue
            live.pop("motor", None)
        elif stage == 1:
            if cursor < len(GATE):
                return timed_pulse(live, GATE, remaining_frames, "enter the Maku Grove",
                                   "Walk north through the grove passage.", "Reach the Maku Grove.")
            if not settled(state) or not matches_scope(state, GROVE) or not near(state, (128, 480), 8):
                return blocked("maku_expected_grove_arrival_missing")
        else:
            if met:
                briefing_settled = settled(state) and runtime.u8(STORY) & 2 and runtime.u8(MAP_ICON) == 1
                if briefing_settled:
                    quiet = live.get("quiet_frames", 0)
                    if quiet >= BRIEFING_SETTLE_FRAMES:
                        live.update(complete=True, health_after=runtime.u8(HEALTH),
                                    max_health_after=runtime.u8(MAX_HEALTH))
                        return None
                    hold = min(remaining_frames, BRIEFING_SETTLE_FRAMES - quiet)
                    live["quiet_frames"] = quiet + hold
                    return control("neutral", "observe the end of the Maku briefing",
                                   "The briefing has ended.", "Confirm settled control and the Mushroom Grotto lead.",
                                   hold)
                live.pop("quiet_frames", None)
                elapsed = live.get("briefing_frames", 0)
                if elapsed >= 6000:
                    return blocked("maku_briefing_did_not_settle")
                budget = min(remaining_frames, 6000 - elapsed)
                text = live.setdefault("text", {"stage": 2})
                if text.get("cursor") == len(TEXT_INPUT):
                    text.pop("cursor")
                if state["msg_sub"] or text.get("cursor") or text.get("elapsed"):
                    pick = timed_pulse(text, TEXT_INPUT, budget, "read the Maku briefing",
                                       "The Maku Tree is speaking.", "Advance the briefing text.")
                else:
                    pick = control("neutral", "observe the end of the Maku briefing",
                                   "Wait for the text to close.",
                                   "Confirm settled control.", min(budget, 12))
                live["briefing_frames"] = elapsed + pick["hold_frames"]
                return pick
            spent = live.get("approach_frames", 0)
            if spent >= 480:
                return blocked("maku_briefing_did_not_start")
            if state["msg_sub"]:
                # The tree can speak before it sets the met bit.
                live["approach_frames"] = spent + 4
                return control("a", "read the Maku briefing", "The Maku Tree is speaking.",
                               "Advance the briefing text.", 4, 16)
            hold = min(16, remaining_frames, 480 - spent)
            live["approach_frames"] = spent + hold
            action = "neutral" if not settled(state) else ("up" if state["y"] > 218 else "left")
            return control(action, "speak with the Maku Tree", "Follow the grove path to the tree.",
                           "Trigger the first Maku Tree briefing.", hold)
        live["stage"] = stage + 1
        live.pop("cursor", None)
