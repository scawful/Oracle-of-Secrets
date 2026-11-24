"""Recover the verified Link's House continue using ordinary controls."""

from lakesnes_gauntlet import WRAM_TEXT_SUB

MESSAGE_BUFFER_OFFSET = 0x7E1CD9  # MSGBFROFF in Core/ram.asm


def inactive_gameplay_text(runtime, state: dict) -> bool:
    """Recognize retained text-engine bytes after control returns to the player.

    The verified ROM's ordinary message entry at $05:E219 switches to modal
    $0E/$02. A retained text phase and buffer cursor in settled Light World
    play do not imply that the message ID currently names a visible textbox.
    """
    from campaign_intro import HARBOR_MAKU_SHA256

    return (getattr(runtime, "rom_sha256", None) == HARBOR_MAKU_SHA256
            and state["module"] in (7, 9, 11) and state["sub"] == 0 and state["bright_q"] == 15
            and state.get("game_state") == 2 and state.get("saved_world") == 0
            and state.get("msg_sub") == 1
            and runtime.u8(WRAM_TEXT_SUB) == 3 and runtime.u8(MESSAGE_BUFFER_OFFSET) == 0x3A)


def house_respawn_exit(runtime, state: dict, memory: dict, remaining_frames: int) -> dict | None:
    """Cross the south door after a continue leaves an inactive message byte."""
    from campaign_intro import HARBOR_MAKU_SHA256, control

    if (runtime.rom_sha256 != HARBOR_MAKU_SHA256 or state["game_state"] != 2
            or state["saved_world"] != 0 or state["msg_sub"] != 1 or state["message"] != 3
            or remaining_frames <= 0):
        memory.clear()
        return None

    doorway = (state["indoors"] and state["room"] == 0x104 and state["module"] == 7
               and state["sub"] == 0 and state["bright_q"] == 15
               and 2416 <= state["x"] <= 2432 and 8632 <= state["y"] <= 8678
               and inactive_gameplay_text(runtime, state))
    if doorway and "door_frames" not in memory:
        memory["door_frames"] = 0
    if "door_frames" not in memory:
        return None
    if (not state["indoors"] and state["module"] == 9 and state["sub"] == 0
            and state["bright_q"] == 15):
        # The arrival lands at the edge of the re-entry hitbox. Use the
        # same straight south porch approach as the measured starting route.
        if (state["area"] == 0x33 and 1960 <= state["x"] <= 1992 and 3448 <= state["y"] < 3601
                and inactive_gameplay_text(runtime, state)):
            spent = memory.get("porch_frames", 0)
            hold = min(12, 120 - spent, remaining_frames)
            if hold <= 0:
                return {"status": "blocked", "reason": "house_respawn_porch_did_not_clear"}
            memory["porch_frames"] = spent + hold
            return control("down", "clear Link's house porch after continue",
                           "Open beach lies below the porch.",
                           "Walk south to open sand before choosing a route.", hold,
                           min(8, remaining_frames - hold), area=0x33, carried_message=3)
        memory.clear()
        return None
    if doorway:
        hold = min(12, 48 - memory["door_frames"], remaining_frames)
        if hold <= 0:
            return {"status": "blocked", "reason": "house_respawn_south_door_did_not_open"}
        memory["door_frames"] += hold
        return control("down", "leave Link's house after continue", "The south doorway is open.",
                       "Walk out through the south door.", hold, min(8, remaining_frames - hold),
                       room=0x104, carried_message=3)
    if state["module"] in (8, 9, 0x0F, 0x10):
        waited = memory.get("settle_frames", 0)
        hold = min(36, 180 - waited, remaining_frames)
        if hold <= 0:
            return {"status": "blocked", "reason": "house_respawn_exit_did_not_settle"}
        memory["settle_frames"] = waited + hold
        return control("neutral", "settle Link's house exit", "The doorway is loading the exterior.",
                       "Wait for Link to reach the porch.", hold, expected_area=0x33)
    memory.clear()
    return None
