"""Plan and execute screen-only navigation in a local campaign."""

from __future__ import annotations

import base64
from binascii import Error as Base64Error
from collections import Counter
from io import BytesIO
import json
from statistics import median

from PIL import Image, UnidentifiedImageError

if __package__:
    from .campaign_model import ACTIONS, CampaignModelError, chat_json
else:
    from campaign_model import ACTIONS, CampaignModelError, chat_json

_FRAME_SIZE = (256, 224)
_GRID_SIZE = (64, 56)
_DIRECTIONS = ("up", "down", "left", "right")
_GOALS = ("door", "talk", "tool", "walk", "screen")
_POINT = {"type": "array", "items": {"type": "integer", "minimum": -1, "maximum": 100},
          "minItems": 2, "maxItems": 2}
_SHORT_TEXT = {"type": "string", "minLength": 1, "maxLength": 120}
_PROPERTIES = {
    "kind": {"type": "string", "enum": list(_GOALS)},
    "player": _POINT,
    "target": _POINT,
    "label": _SHORT_TEXT,
    "cue": _SHORT_TEXT,
    "button": {"type": "string", "enum": list(ACTIONS)},
}
_SCHEMA = {"type": "object", "properties": _PROPERTIES,
           "required": list(_PROPERTIES), "additionalProperties": False}
_PROMPT = (
    "Plan one small navigation goal for a first-time SNES player. Use only the "
    "game screenshot and any visible prior observations. Choose a visible nearby "
    "landmark reachable on open ground. Prefer an actual open doorway or path toward "
    "new ground, otherwise investigate a visible NPC or sign. The image origin "
    "is the upper-left. Give player and target as integer pixel-percent points "
    "[x,y] from 0 to 100, using the base of each sprite/door for the aim point. "
    "For kind door, place target at the middle of the open passage threshold, "
    "not a wall, carpet or decorative object. For talk, target the NPC or sign "
    "and set button a. For tool, name why the visible equipped tool is appropriate "
    "for a visible object and set button y or b. For walk, target reachable ground. "
    "For door or walk set button neutral because the controller will walk. "
    "If this is a menu, dialogue, fade or you cannot find the player, use kind "
    "screen, player and target [-1,-1], and one appropriate controller button "
    "or neutral to wait. Keep label and cue nonempty and at most 120 characters each. "
    "Tie them to distinct "
    "visible features; do not invent hidden doors or assume game progress."
)


def _point(value: object, *, screen: bool) -> bool:
    return (isinstance(value, list) and len(value) == 2
            and all(type(item) is int and (-1 if screen else 0) <= item <= 100 for item in value))


def select_goal(
    frame_png: bytes, player_history: list[dict], *,
    endpoint: str, model: str, timeout: float, previous: str = "", objective: str = "", landmarks=(),
) -> dict:
    """Select a visible goal, two screen locations and an interaction."""
    history = [{key: row[key][:200] for key in ("action", "cue", "visible_outcome")
                if isinstance(row.get(key), str)}
               for row in player_history[-5:] if isinstance(row, dict)]
    prompt = _PROMPT
    if previous:
        prompt += (" The previous visual goal stalled or ended: " + previous[:120]
                   + ". If it still appears blocked, choose another visible goal or approach.")
    if landmarks:
        prompt += (" Past visible landmarks (player observations, outcomes can be uncertain): "
                   + json.dumps(list(landmarks)[-6:], ensure_ascii=False))
    if objective:
        prompt += (" The player was given this objective: "
                   + json.dumps(objective[:300]) + ". Continue to choose only a visible target.")
    frame = _open_frame(frame_png)
    enlarged = BytesIO()
    frame.resize((512, 448), Image.Resampling.NEAREST).save(enlarged, format="PNG")
    image = "data:image/png;base64," + base64.b64encode(enlarged.getvalue()).decode("ascii")
    goal = chat_json([
        {"role": "system", "content": prompt},
        {"role": "user", "content": [
            {"type": "text", "text": "Prior observations: " + json.dumps(history)},
            {"type": "image_url", "image_url": {"url": image}},
        ]},
    ], endpoint=endpoint, model=model, timeout=timeout, schema=_SCHEMA,
       allow_reasoning_json=True)
    if set(goal) != set(_PROPERTIES):
        raise CampaignModelError("model returned an invalid visual goal (field set)")
    if goal["kind"] not in _GOALS:
        raise CampaignModelError("model returned an invalid visual goal (kind)")
    screen = goal["kind"] == "screen"
    expected_button = {"talk": ("a",), "tool": ("b", "y"),
                       "door": ("neutral",), "walk": ("neutral",), "screen": ACTIONS}
    # Walk/door execution always derives a direction from the two points.
    # A model-proposed cardinal button on those kinds is redundant. The menu
    # branch only uses its button, so coordinates there have no meaning.
    if screen and all(_point(goal[k], screen=True) for k in ("target", "player")):
        goal = {**goal, "target": [-1, -1], "player": [-1, -1]}
    if goal["kind"] in ("walk", "door") and goal["button"] in _DIRECTIONS:
        goal = {**goal, "button": "neutral"}
    for key in ("player", "target"):
        if not _point(goal[key], screen=screen):
            raise CampaignModelError(f"model returned an invalid visual goal ({key} coordinates)")
    if goal["button"] not in expected_button[goal["kind"]]:
        raise CampaignModelError("model returned an invalid visual goal (button for kind)")
    for key in ("label", "cue"):
        if not isinstance(goal[key], str) or not goal[key].strip() or len(goal[key]) > 120:
            raise CampaignModelError(f"model returned an invalid visual goal ({key} text)")
    return goal


def _open_frame(frame_png: bytes) -> Image.Image:
    try:
        if len(frame_png) > 4 * 1024 * 1024:
            raise ValueError
        with Image.open(BytesIO(frame_png)) as image:
            if image.format != "PNG" or image.size != _FRAME_SIZE:
                raise ValueError
            return image.convert("RGB")
    except (OSError, TypeError, ValueError, UnidentifiedImageError) as error:
        raise CampaignModelError("navigation expects a native 256x224 PNG screenshot") from error


def _grid(frame: Image.Image) -> bytes:
    return frame.convert("L").resize(_GRID_SIZE, Image.Resampling.BOX).tobytes()


def _background_motion(before: bytes, after: bytes) -> tuple[str, tuple[int, int]]:
    """Compare the median of separated background patches across 4 px offsets."""
    width, _ = _GRID_SIZE
    tiles = tuple(
        tuple(y * width + x for y in range(top, top + 12, 2)
              for x in range(left, left + 18, 2))
        for top in (9, 27, 38) for left in (7, 23, 39)
    )

    def score(x: int, y: int) -> float:
        shift = y * width + x
        return median(sum(abs(before[i] - after[i + shift]) <= 9 for i in tile)
                      / len(tile) for tile in tiles)

    stationary = score(0, 0)
    if stationary >= 0.82:
        return "stable", (0, 0)
    best, x, y = max((score(x, y), x, y) for x in range(-4, 5) for y in range(-4, 5))
    if (x or y) and best >= 0.70 and best - stationary >= 0.20:
        return "camera_shift", (4 * x, 4 * y)
    if stationary >= 0.45:
        return "stable", (0, 0)
    return "scene_change", (0, 0)


def _palette(pixel: tuple[int, int, int]) -> int:
    r, g, b = pixel
    return (r >> 4) * 256 + (g >> 4) * 16 + (b >> 4)


def _actor_features(frame: Image.Image, origin: list[int]) -> list[list[int]]:
    """Record small patches of colors uncommon on adjacent scenery."""
    px, py = origin
    local = {}
    surroundings: Counter = Counter()
    pixels = frame.load()
    for y in range(max(0, py - 21), min(frame.height, py + 13), 2):
        for x in range(max(0, px - 21), min(frame.width, px + 22), 2):
            color = _palette(pixels[x, y])
            dx, dy = x - px, y - py
            if -10 <= dx <= 10 and -17 <= dy <= 3:
                local[dx, dy] = color
            else:
                surroundings[color] += 1
    frequencies = Counter(local.values())
    colors = {color for color, count in frequencies.items()
              if count >= 2 and surroundings[color] <= count // 3}
    return [[x, y, color] for (x, y), color in local.items() if color in colors][:60]


def _track_actor(frame: Image.Image, origin: list[int],
                 features: list[list[int]]) -> list[int] | None:
    if len(features) < 7:
        return None
    pixels = frame.load()
    ox, oy = origin
    best_match = 0
    best_distance = 999
    position = None
    for y in range(max(18, oy - 23), min(frame.height - 7, oy + 24)):
        for x in range(max(11, ox - 23), min(frame.width - 11, ox + 24)):
            matches = sum(_palette(pixels[x + dx, y + dy]) == color
                          for dx, dy, color in features)
            distance = abs(x - ox) + abs(y - oy)
            if matches > best_match or matches == best_match and distance < best_distance:
                best_match, best_distance, position = matches, distance, [x, y]
    if best_match / len(features) >= 0.62:
        return position
    return None


def _pixels(point: list[int]) -> list[int]:
    return [round(value * (size - 1) / 100) for value, size in zip(point, _FRAME_SIZE)]


def _decision(action: str, state: dict, expectation: str) -> tuple[dict, dict]:
    state["last_action"] = action
    state["age"] += 1
    return {"action": action, "expectation": expectation, "cue": state["goal"]["cue"]}, state


def _advance(state: dict) -> tuple[dict, dict]:
    goal = state["goal"]
    kind = goal["kind"]
    if kind == "screen":
        return _decision(goal["button"], state, "The screen or its prompt may change.")
    px, py = state["player"]
    tx, ty = state["target"]
    horizontal = "right" if tx > px else "left"
    vertical = "down" if ty > py else "up"
    dx, dy = abs(tx - px), abs(ty - py)
    if dx < dy:
        ordered = [vertical, horizontal, "right" if horizontal == "left" else "left"]
    else:
        ordered = [horizontal, vertical, "up" if vertical == "down" else "down"]
    ordered.extend(action for action in _DIRECTIONS if action not in ordered)
    if kind in ("talk", "tool") and max(dx, dy) <= (14 if kind == "talk" else 20):
        if max(dx, dy) > 6 and state["last_action"] != ordered[0]:
            return _decision(ordered[0], state, f"I may face {goal['label']}.")
        expectation = (f"I may interact with {goal['label']}." if kind == "talk"
                       else f"The equipped tool may affect {goal['label']}.")
        return _decision(goal["button"], state, expectation)
    if kind == "door":
        crossing = state.get("crossing")
        if not crossing and max(dx, dy) <= 8 and state["last_action"] in _DIRECTIONS:
            crossing = state["crossing"] = state["last_action"]
        if crossing:
            ordered = [crossing, *(action for action in ordered if action != crossing)]
    direction = next(action for action in ordered if action not in state["blocked"])
    expectation = f"I may move {direction} toward {goal['label']}."
    if direction != ordered[0]:
        expectation = f"I may move {direction} around the previous obstacle toward {goal['label']}."
    return _decision(direction, state, expectation)


def navigate(
    frame_png: bytes,
    player_history: list[dict],
    navigation_state: dict | None,
    *,
    endpoint: str,
    model: str,
    timeout: float,
    objective: str = "",
    landmarks=(),
) -> tuple[dict, dict]:
    """Return one action plus JSON-only state from visible screen observations.

    Leave objective empty for blind play. An operator-supplied objective enables
    informed navigation. It guides visible target selection and resets a prior
    goal when changed.
    """
    frame = _open_frame(frame_png)
    grid = _grid(frame)
    saved = navigation_state or {}
    if not isinstance(saved, dict) or (saved and saved.get("version") != 1):
        raise CampaignModelError("invalid navigation checkpoint state")
    old_goal = saved.get("goal", {})
    dark = sum(value <= 8 for value in grid) / len(grid)
    if dark >= 0.94 or (saved.get("crossing") and dark >= 0.55):
        pause = {"kind": "screen", "player": [-1, -1], "target": [-1, -1],
                 "button": "neutral", "label": "Dark transition",
                 "cue": "Most of the gameplay picture is black."}
        state = {"version": 1, "objective": objective, "goal": pause,
                 "age": 0, "feedback": "dark_transition"}
        return _decision("neutral", state, "A visible scene may appear after the fade.")
    if (saved.get("version") == 1 and saved.get("objective", "") == objective
            and old_goal and old_goal["kind"] != "screen"):
        try:
            prior = base64.b64decode(saved["background"], validate=True)
            if len(prior) != len(grid):
                raise ValueError
        except (ValueError, TypeError, KeyError, Base64Error) as error:
            raise CampaignModelError("invalid saved navigation screenshot sample") from error
        motion, (dx, dy) = _background_motion(prior, grid)
        last = saved["last_action"]
        if motion != "scene_change" and last in _DIRECTIONS and saved["age"] < 20:
            origin = saved["player"]
            found = _track_actor(frame, origin, saved["features"])
            moved = False
            if found:
                world_dx, world_dy = found[0] - origin[0] - dx, found[1] - origin[1] - dy
                moved = {"left": -world_dx, "right": world_dx,
                         "up": -world_dy, "down": world_dy}[last] >= 3
            elif motion == "camera_shift":
                # Camera translation alone is not proof the player walked.
                found = [origin[0] + dx, origin[1] + dy]
            if moved:
                state = {**saved, "blocked": [], "feedback": "player_or_camera_displacement"}
            elif not found and saved.get("crossing") == last and not saved.get("crossing_grace"):
                # Link can disappear at the edge of a visible exit before the
                # transition starts. One extra forward attempt is still a prediction.
                state = {**saved, "crossing_grace": True, "feedback": "threshold_untracked"}
            else:
                state = {**saved, "blocked": [*saved["blocked"], last],
                         "feedback": "no_directional_progress" if found else "player_untracked"}
            if len(state["blocked"]) < 3:
                state["scene_feedback"] = motion
                state["camera_shift"] = [dx, dy]
                state["player"] = found or origin
                state["target"] = [saved["target"][0] + dx, saved["target"][1] + dy]
                state["background"] = base64.b64encode(grid).decode("ascii")
                reached = (old_goal["kind"] == "walk" and found
                           and max(abs(a - b) for a, b in zip(found, state["target"])) <= 8)
                if not reached:
                    return _advance(state)

    goal = select_goal(frame_png, player_history, endpoint=endpoint, model=model,
                       timeout=timeout, previous=old_goal.get("label", ""), objective=objective, landmarks=landmarks)
    player = _pixels(goal["player"])
    state = {"version": 1, "objective": objective, "goal": goal, "player": player,
             "target": _pixels(goal["target"]),
             "background": base64.b64encode(grid).decode("ascii"),
             "features": _actor_features(frame, player) if goal["kind"] != "screen" else [],
             "blocked": [], "last_action": None, "age": 0, "feedback": "new_goal"}
    return _advance(state)
