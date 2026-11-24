"""First-visit route from Crossroads to the east edge of Lost Woods."""

# Contacts and intermediate poses measured during the earned Crossroads return.
_CROSSINGS = {
    0x12: (1248, 1512, 5, "down", 0x1A, "Take the southeast lane out of Crossroads"),
    0x1A: (1512, 1760, 5, "right", 0x1B, "Take the eastern road toward Wayward"),
    0x1B: (1720, 2024, 5, "down", 0x23, "Enter Wayward from the north"),
    0x23: (1560, 2752, 5, "left", 0x2A, "Leave Wayward for the forest clearing"),
    0x2A: (1048, 2712, 4, "left", 0x29, "Enter Lost Woods from the east"),
}
_EAST_ROAD = ((1352, 1624), (1352, 1696), (1408, 1760))
_MEMORY = "woods_approach"


def approach(state: dict, memory: dict) -> dict | None:
    """Return the next walking goal for the verified first-visit ROM.

    The caller selects the exact ROM and D1 objective. Persist `memory` with
    the campaign policy so stopping mid-road preserves the detour order.
    """
    if state["indoors"]:
        return None
    area = state["area"]
    if area != 0x1A:
        memory.pop(_MEMORY, None)
    if area not in _CROSSINGS:
        return None
    scope = {"indoors": 0, "area": area}
    if area == 0x1A:
        # This detour starts on the north road from Crossroads. A southern
        # arrival is already beyond that origin and uses ordinary routing.
        if _MEMORY not in memory:
            if not (1200 <= state["x"] <= 1300 and 1504 <= state["y"] <= 1640):
                return None
            memory[_MEMORY] = {"index": 0}
        lane = memory[_MEMORY]
        while lane["index"] < len(_EAST_ROAD):
            x, y = _EAST_ROAD[lane["index"]]
            if abs(state["x"] - x) > 5 or abs(state["y"] - y) > 5:
                return {"kind": "waypoint", "name": "Stay on the eastern road",
                        "x": x, "y": y, "tolerance": 5, "scope": scope}
            lane["index"] += 1
    x, y, tolerance, direction, target, name = _CROSSINGS[area]
    return {"kind": "transition", "name": name, "x": x, "y": y,
            "tolerance": tolerance, "direction": direction, "scope": scope,
            "destination": {"indoors": 0, "area": target}}
