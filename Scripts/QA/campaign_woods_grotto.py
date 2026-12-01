"""Controller route from the Lost Woods exit to Mushroom Grotto on fc242b82."""
from campaign_intro import HARBOR_MAKU_ROMS, HARBOR_MAKU_SHA256  # noqa: F401 (tests)

FORM = 0x7E02B2
FACING = 0x7E002F
SWORD = 0x7EF359
SHIELD = 0x7EF35A
SPRITE_ACTION = 0x7E0D80
MEMORY = "woods_grotto"

# Follow these positions in order. The southern detour crosses Minish terrain.
_MINISH_TRAIL = (
    (456, 2712), (456, 2752), (408, 2752), (408, 2768), (408, 2832),
    (376, 2832), (312, 2832), (312, 2848), (304, 2848), (304, 2856),
    (296, 2856), (296, 2864), (288, 2864), (288, 2888), (264, 2888),
    (264, 2928), (248, 2928), (184, 2928), (120, 2928), (120, 2904),
    (120, 2840), (120, 2776), (144, 2776), (208, 2776), (208, 2760),
    (208, 2696), (208, 2632), (208, 2584),
)
_PORTAL_EXIT = ((296, 2632), (272, 2632), (272, 2648), (240, 2648),
                (240, 2616), (208, 2616))
_SOUTH_TRAIL = ((368, 1440), (368, 1376), (368, 1368), (384, 1368))
_NORTH_TRAIL = (
    (400, 1256), (376, 1256), (376, 1248), (368, 1248), (368, 1240),
    (352, 1240), (352, 1232), (320, 1232), (320, 1296), (320, 1344),
    (272, 1344), (272, 1280), (272, 1232), (240, 1232), (240, 1224),
    (216, 1224), (216, 1216), (208, 1216), (208, 1208), (184, 1208),
    (184, 1200), (168, 1200), (168, 1184), (152, 1184), (152, 1168),
    (144, 1168), (144, 1160), (112, 1160), (112, 1096), (112, 1064),
)
_CUTS = ((368, 1384, "up"), (208, 1208, "left"), (168, 1192, "up"))
_DIRECTION = {"up": 0, "down": 2, "left": 4, "right": 6}


def _near(state, x, y, tolerance=3):
    return max(abs(state["x"] - x), abs(state["y"] - y)) <= tolerance


def _goal(area, x, y, name, direction=None, destination=None, tolerance=4):
    result = {"kind": "waypoint", "x": x, "y": y, "tolerance": tolerance,
              "name": name, "scope": {"indoors": 0, "area": area}}
    if direction:
        result.update(kind="transition", direction=direction, destination=destination)
    return {"goal": result}


def _input(button, hold, release, cue):
    return {"control": {"status": "running", "action": button, "skill": "woods_traversal",
                        "cue": cue, "expectation": "Continue the measured trail using ordinary controls.",
                        "hold_frames": hold, "release_frames": release}}


def _walk(state, x, y):
    dx, dy = x - state["x"], y - state["y"]
    delta, forward, back = max((dx, "right", "left"), (dy, "down", "up"),
                               key=lambda axis: abs(axis[0]))
    return forward if delta > 0 else back, min(12, max(1, round(abs(delta) / 1.5)))


def _trail(runtime, state, progress, key, path, *, cut=False):
    index = progress.get(key, 0)
    while index < len(path) and _near(state, *path[index]):
        index += 1
    progress[key] = index
    if index == len(path):
        return None
    button, hold = _walk(state, *path[index])
    pose = [key, index, state["x"], state["y"], button]
    progress["stalls"] = progress.get("stalls", 0) + 1 if progress.get("last_pose") == pose else 0
    progress["last_pose"] = pose
    if cut and progress["stalls"] in (2, 5) and runtime.u8(FACING) == _DIRECTION[button]:
        if any(button == direction and _near(state, x, y, 5) for x, y, direction in _CUTS):
            return _input("b", 1, 17, "Cut the bush blocking the Grotto trail")
    if progress["stalls"] >= 9:
        return {"blocked": "woods_trail_contact_stalled"}
    return _input(button, hold, 1, "Follow the measured forest trail")


def _scrub(runtime, state, progress):
    sprite = next((sprite for sprite in runtime.list_active_sprites()
                   if (sprite["type"], sprite["subtype"], sprite["x"], sprite["y"])
                   == (0x14, 0, 400, 1280)), None)
    stage = progress.get("scrub_stage", "shield")
    if stage == "done":
        return None
    if sprite is None and stage == "leave":
        progress["scrub_stage"] = "done"
        return None
    if sprite is None:
        return {"blocked": "grotto_scrub_not_observed"}
    action = runtime.u8(SPRITE_ACTION + sprite["slot"])
    if sprite["state"] == 6:
        progress["scrub_stage"] = "leave"
        if progress.get("leave_waits", 0) >= 8:
            return {"blocked": "grotto_scrub_did_not_leave"}
        progress["leave_waits"] = progress.get("leave_waits", 0) + 1
        return _input("neutral", 20, 0, "Wait for the subdued Scrub to leave")
    if action == 5:
        progress["scrub_stage"] = "talk"
        if state["y"] > 1291:
            return _input("up", min(12, max(1, (state["y"] - 1288) // 2)), 1,
                          "Approach the subdued Business Scrub")
        if progress.get("talk_attempts", 0) >= 6:
            return {"blocked": "grotto_scrub_dialogue_did_not_open"}
        progress["talk_attempts"] = progress.get("talk_attempts", 0) + 1
        return _input("a", 1, 18, "Talk to the subdued Business Scrub")
    if not (394 <= state["x"] <= 398 and 1360 <= state["y"] <= 1371):
        button, hold = _walk(state, 396, 1366)
        return _input(button, hold, 1, "Align the shield under the Business Scrub")
    if runtime.u8(FACING) != 0:
        return _input("up", 2, 1, "Face north so the shield reflects the nut")
    if progress.get("shield_waits", 0) >= 20:
        return {"blocked": "grotto_scrub_did_not_subdue"}
    progress["shield_waits"] = progress.get("shield_waits", 0) + 1
    return _input("neutral", 24, 0, "Wait for the north-facing shield to return the Scrub nut")


def approach(runtime, state, memory):
    """Return a goal, a running control, or an explicit guarded stall."""
    if (runtime.rom_sha256 not in HARBOR_MAKU_ROMS or state["indoors"] or state["module"] != 9
            or state["sub"] != 0 or state["area"] not in (0x28, 0x18, 0x10)):
        return None
    area = state["area"]
    form = runtime.u8(FORM)
    progress = memory.get(MEMORY, {})
    if progress.get("area") != area:
        if area == 0x28 and not (_near(state, 480, 2712, 16) or _near(state, 208, 2584, 28)
                                 or _near(state, 296, 2624, 32)):
            return None
        if area == 0x10 and not _near(state, 368, 1504, 24):
            return None
        progress = memory[MEMORY] = {"area": area}
    if area == 0x28:
        if form == 5:
            if not progress.get("north") and not _near(state, 208, 2584, 5):
                move = _trail(runtime, state, progress, "minish_trail", _MINISH_TRAIL)
                if move:
                    return move
            progress["north"] = True
            if _near(state, 296, 2624, 2):
                attempts = progress.get("portal_contacts", 0)
                if attempts >= 3:
                    return {"blocked": "north_woods_portal_did_not_restore_form"}
                progress["portal_contacts"] = attempts + 1
                return _input("right", 2, 10, "Step onto the northern portal contact")
            return _goal(area, 296, 2624, "Touch the northern portal to return to normal size",
                         tolerance=2)
        if form != 0 or (not progress.get("north") and not (
                         _near(state, 296, 2624, 32) or _near(state, 208, 2584, 28))):
            return None
        if progress.get("north") or _near(state, 296, 2624, 24):
            progress["north"] = True
            move = _trail(runtime, state, progress, "portal_exit", _PORTAL_EXIT)
            if move:
                return move
        return _goal(area, 208, 2584, "Leave the forest for Toadstool Woods", "up",
                     {"indoors": 0, "area": 0x18})
    if form != 0:
        return None
    if area == 0x18:
        return _goal(area, 368, 1560, "Take the north road to Mushroom Grotto", "up",
                     {"indoors": 0, "area": 0x10})
    if not (runtime.u8(SWORD) and runtime.u8(SHIELD)):
        return None
    move = _trail(runtime, state, progress, "south", _SOUTH_TRAIL, cut=True)
    if move:
        return move
    combat = _scrub(runtime, state, progress)
    if combat:
        return combat
    move = _trail(runtime, state, progress, "north_trail", _NORTH_TRAIL, cut=True)
    if move:
        return move
    return _goal(area, 112, 1054, "Walk into Mushroom Grotto", "up",
                 {"indoors": 1, "room": 0x04A}, tolerance=5)
