"""Controller route for a learned Song of Soaring from Garrison to Sky Spire."""
from __future__ import annotations


def validate_goal(goal):
    if (goal.get("destination") != "sky-spire" or goal.get("origin") != "royal-garrison"
            or set(goal) - {"kind", "origin", "destination", "name"}):
        raise ValueError("Supported flight leg: royal-garrison to sky-spire")


def next_input(runtime, state, memory, capacity):
    phase = memory.get("phase", "departure")
    evidence = {"phase": phase, "observed_area": state["area"], "destination_area": 0x8C}

    def blocked(reason):
        return {"status": "blocked", "reason": reason, "evidence": evidence}

    def press(button, frames, reason):
        hold = min(capacity, frames)
        if hold < 1:
            return blocked("flight frame budget exhausted")
        release = min(2, capacity - hold) if button != "neutral" else 0
        memory["elapsed"] = memory.get("elapsed", 0) + hold + release
        return {"action": button, "skill": "Song of Soaring", "cue": reason,
                "expectation": "Observe the bird, the travel map or a settled arrival.",
                "hold_frames": hold, "release_frames": release, "evidence": evidence}

    if memory.get("elapsed", 0) >= 900:
        return blocked("flight did not reach a settled destination within 900 frames")
    outside = (not state["indoors"] and state["module"] == 9 and state["sub"] == 0
               and state["bright_q"] == 15 and not state["msg_sub"])
    if phase == "departure":
        if not outside or state["area"] != 0x83:
            return blocked("reach Royal Garrison outdoors through normal play")
        flute, songs = runtime.u8(0x7EF34C), runtime.u8(0x7EF3B1)
        learned = bool(songs & 4) if songs & 0x80 else flute >= 4
        if not flute or not learned or runtime.u8(0x7EF3B2) != 0xA5:
            return blocked("earn the Ocarina, Song of Soaring and Sky Spire travel pin")
        if runtime.u8(0x7E030F) != 3 or runtime.u8(0x7E0202) != 0x0D:
            return blocked("bind the learned Song of Soaring to the Ocarina on Y in the menu")
        memory["phase"] = "pickup"
        return press("y", 4, "Play the equipped Song of Soaring at Royal Garrison.")

    if phase in ("pickup", "picker"):
        carried = bool(runtime.u8(0x7E02DA))
        if carried:
            memory["carried"] = True
        picker = state["module"] == 0x0E and state["sub"] == 0x0A and runtime.u8(0x7E0200) == 5
        if not picker:
            return press("neutral", 4, "Wait for the travel bird and its map.")
        if not memory.get("carried"):
            return blocked("travel map appeared without observing the bird pick up Link")
        if runtime.u8(0x7EC13D) != 2:
            return blocked("the travel map is showing a different world")
        if runtime.u8(0x7E00C8) or state["bright_q"] != 15:
            return press("neutral", 4, "Wait for the travel map to accept input.")
        memory["phase"] = "picker"
        pin = runtime.u8(0x7E1AF0)
        evidence["observed_pin"] = pin
        if pin != 7:
            if pin > 7 or memory.get("next_presses", 0) >= 12:
                return blocked("Sky Spire is unavailable in the current travel picker")
            memory["next_presses"] = memory.get("next_presses", 0) + 1
            return press("right", 4, "Move the travel picker toward Sky Spire.")
        memory["phase"] = "landing"
        return press("a", 4, "Choose Sky Spire on the Lyra Sea travel map.")

    if outside and state["area"] == 0x8C and not runtime.u8(0x7E02DA) and not runtime.u8(0x7EC13E):
        return {"status": "reached", "evidence": {**evidence, "settled_area": 0x8C}}
    return press("neutral", 4, "Wait for the bird to release Link on Sky Spire.")
