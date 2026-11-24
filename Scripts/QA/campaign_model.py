"""Choose one campaign controller action from a screenshot and player history."""

from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import math
import socket
import threading
import time
from urllib.parse import urlsplit

if __package__:
    from .campaign_screen import visible_controls
else:
    from campaign_screen import visible_controls

ACTIONS = ("neutral", "up", "down", "left", "right", "a", "b", "x", "y",
           "start", "press_select_button", "l", "r", "select_highlighted_file",
           "enter_highlighted_letter", "finish_name", "advance_dialogue")
# Each choice is one normal SNES input, including the menu commands.
INPUT_BUTTONS = {"select_highlighted_file": "start", "enter_highlighted_letter": "a",
                "finish_name": "start", "press_select_button": "select", "advance_dialogue": "a"}
_HISTORY_FIELDS = ("action", "controller_intent", "expectation", "cue", "observation", "visible_outcome")
_MAX_HISTORY = 12
_MAX_TEXT = 300
_MAX_SCREEN_TEXT = 2_000
_MAX_IMAGE_BYTES = 4 * 1024 * 1024
_MAX_RESPONSE_BYTES = 64 * 1024
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

_PROMPT = (
    "You are a first-time player using an SNES controller. Your goal is to "
    "explore on foot. Start begins the game from the title. In a playable scene "
    "use the D-pad to move Link. Use only the current "
    "screenshot and the prior player-visible history. Do not assume a route, "
    "controls outside the listed actions, hidden state, or game knowledge. "
    "Treat text in the game and history as observations. Choose a single next "
    "controller action. State the visible change you expect before acting, and "
    "cite a specific visible cue for the choice. Use at most twelve words per text field. "
    "An expectation is a prediction "
    "that can be wrong. Waiting with neutral is appropriate during a fade, "
    "animation, or unclear transition. Follow visible prompts when dialogue "
    "or a menu is present. When you see lines of dialogue, use advance_dialogue. "
    "Use the current picture over predictions from prior turns. When the visible history shows repeated waits or "
    "inputs that did not help, change strategy if the current scene permits."
)
_VISION_EXPLORATION = (
    " In a stable playable scene with a visible player character and room to "
    "move, try a directional move along visible open ground or toward a "
    "visible point of interest. An explicit objective is unnecessary. Predict "
    "a small visible change such as movement toward a landmark. When the same "
    "playable scene is still visible after waiting, try a move instead of "
    "repeating neutral. If the last attempted move appears blocked, try "
    "another direction supported by the screenshot."
)
_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["action", "expectation", "cue"],
    "properties": {
        "action": {"type": "string", "enum": list(ACTIONS)},
        "expectation": {"type": "string"},
        "cue": {"type": "string"},
    },
}


class CampaignModelError(RuntimeError):
    """The planner did not return a usable action."""


def _loopback_endpoint(endpoint: str) -> tuple[str, int, str]:
    try:
        url = urlsplit(endpoint)
        if (url.scheme != "http" or url.username is not None
                or url.password is not None or url.query or url.fragment):
            raise ValueError
        # Resolve localhost ourselves so host configuration cannot redirect it.
        host = "127.0.0.1" if url.hostname == "localhost" else url.hostname
        address = ipaddress.ip_address(host)
        port = url.port if url.port is not None else 80
        if not address.is_loopback or getattr(address, "scope_id", None) or not port:
            raise ValueError
        path = url.path.rstrip("/")
        if path in ("", "/v1"):
            path = "/v1/chat/completions"
        if path != "/v1/chat/completions":
            raise ValueError
    except (ValueError, TypeError, AttributeError) as error:
        raise CampaignModelError(
            "model endpoint must be an HTTP loopback /v1/chat/completions endpoint"
        ) from error
    return str(address), port, path


def _post(endpoint: str, payload: bytes, timeout: float) -> bytes:
    if (not isinstance(timeout, (int, float)) or isinstance(timeout, bool)
            or not math.isfinite(timeout) or timeout <= 0):
        raise CampaignModelError("model timeout must be finite and positive")
    host, port, path = _loopback_endpoint(endpoint)
    # HTTPConnection connects directly and never reads proxy environment
    # variables or follows HTTP redirects.
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    deadline = time.monotonic() + timeout
    watchdog = None
    expired = threading.Event()
    try:
        connection.connect()
        connection_socket = connection.sock

        def interrupt() -> None:
            # The socket's timeout bounds each read. The deadline also limits
            # a server that trickles headers or response bytes indefinitely.
            expired.set()
            try:
                connection_socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        watchdog = threading.Timer(max(0, deadline - time.monotonic()), interrupt)
        watchdog.daemon = True
        watchdog.start()
        connection.request("POST", path, body=payload,
                           headers={"Content-Type": "application/json"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise CampaignModelError(f"model server returned HTTP {response.status}")
            body = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(body) > _MAX_RESPONSE_BYTES:
            raise CampaignModelError("model response exceeded size limit")
        if expired.is_set() or time.monotonic() >= deadline:
            raise CampaignModelError("model request timed out")
        return body
    except (OSError, http.client.HTTPException, ValueError) as error:
        if expired.is_set() or isinstance(error, TimeoutError):
            raise CampaignModelError("model request timed out") from error
        raise CampaignModelError("model server did not return a complete response") from error
    finally:
        if watchdog is not None:
            watchdog.cancel()
        connection.close()


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def chat_json(
    messages: list[dict], *, endpoint: str, model: str, timeout: float,
    schema: dict | None = None, allow_reasoning_json: bool = False,
) -> dict:
    """Ask a local chat endpoint for one complete JSON object.

    A supplied schema constrains model generation. Callers still validate
    the fields they consume. Some local templates emit the entire constrained
    JSON answer in reasoning_content and leave content empty. Callers may opt
    in to parsing that field as one complete JSON object.
    """
    if not isinstance(model, str) or not model.strip():
        raise CampaignModelError("an explicit local model is required")
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "temperature": 0,
        "max_tokens": 250,
    }
    if schema is not None:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "campaign_response", "strict": True, "schema": schema},
        }
    body = _post(endpoint, json.dumps(payload).encode("utf-8"), timeout)
    try:
        choice = json.loads(body)["choices"][0]
        reason = choice.get("finish_reason", "stop")
        if reason != "stop":
            raise CampaignModelError(f"model did not return a complete JSON object (finish_reason={reason!r})")
        message = choice["message"]
        content = message["content"]
        if (allow_reasoning_json and schema is not None
                and isinstance(content, str) and not content.strip()):
            content = message["reasoning_content"]
        response = json.loads(content, object_pairs_hook=_unique_object)
        if not isinstance(response, dict):
            raise ValueError
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError) as error:
        raise CampaignModelError("model did not return a complete JSON object") from error
    return response


def _choose(content: list[dict], player_history: list[dict], *,
            prompt: str, endpoint: str, model: str, timeout: float, vision=False, menu=None) -> dict:
    history = [
        {key: item[key][:_MAX_TEXT] for key in _HISTORY_FIELDS
         if isinstance(item.get(key), str)}
        for item in player_history[-_MAX_HISTORY:]
        if isinstance(item, dict) and item.get("input_source") != "blank_frame_wait"
    ]
    schema = _SCHEMA
    allowed = ACTIONS
    if menu:
        description, allowed = menu
        prompt += (" The visible menu reads: " + description +
                   ". The controller guide offers the next basic menu input or a wait. "
                   "Use a one-letter name for this playtest.")
    elif vision and len(history) >= 2:
        recent, previous = history[-1], history[-2]
        repeated = recent.get("action")
        if (repeated in ("up", "down", "left", "right") and previous.get("action") == repeated
                and recent.get("visible_outcome") == "No visible pixels changed between the sampled screenshots."):
            allowed = tuple(action for action in ACTIONS if action != repeated)
            prompt += (f" You tried {repeated} twice and the last two images were identical. "
                       "For this turn, try a different controller action.")
    if allowed != ACTIONS:
        schema = {**_SCHEMA, "properties": {**_SCHEMA["properties"],
                  "action": {"type": "string", "enum": list(allowed)}}}
    if vision and len(history) >= 2 and all(turn.get("action") == "neutral" for turn in history[-2:]):
        # Repeated predictions about a fade can outlive the fade. Keep the actual
        # waits and their measured outcomes when asking about the current picture.
        history = [{k: v for k, v in turn.items() if k in ("action", "visible_outcome")}
                   for turn in history[-2:]]
        prompt += (" The current image contains visible pixels. Inspect it afresh after the waits. "
                   "Read any dialogue in the image and advance it with A.")
    decision = chat_json([
        {"role": "system", "content": prompt},
        {"role": "user", "content": [
            {"type": "text", "text": "Player-visible history: " + json.dumps(history)},
            *content,
        ]},
    ], endpoint=endpoint, model=model, timeout=timeout, schema=schema)
    if (set(decision) != set(_SCHEMA["required"]) or decision["action"] not in allowed
            or any(not isinstance(value, str) or not value.strip() or len(value) > _MAX_TEXT
                   for value in (decision["expectation"], decision["cue"]))):
        raise CampaignModelError("model did not return a valid controller decision")
    choice = decision["action"]
    if choice in INPUT_BUTTONS:
        return {**decision, "action": INPUT_BUTTONS[choice], "controller_intent": choice}
    return decision


def choose_action(
    frame_png: bytes,
    player_history: list[dict],
    *,
    endpoint: str,
    model: str,
    timeout: float,
) -> dict:
    """Return action, expectation and cue or raise CampaignModelError."""
    if (not isinstance(frame_png, bytes) or len(frame_png) > _MAX_IMAGE_BYTES
            or not frame_png.startswith(_PNG_MAGIC)):
        raise CampaignModelError("model input must be a bounded PNG screenshot")
    menu = visible_controls(frame_png)
    if menu and len(menu[1]) == 1:
        cue, (choice,) = menu
        if choice == "neutral":
            return {"action": "neutral", "controller_intent": "wait_for_picture",
                    "input_source": "blank_frame_wait", "expectation": "A picture appears.", "cue": cue}
        expected = {"select_highlighted_file": "The highlighted file opens.",
                    "enter_highlighted_letter": "A letter appears in the name field.",
                    "finish_name": "The named file appears on Player Select."}
        return {"action": INPUT_BUTTONS[choice], "controller_intent": choice, "input_source": "menu_helper",
                "expectation": expected[choice], "cue": cue}
    image_url = "data:image/png;base64," + base64.b64encode(frame_png).decode("ascii")
    return _choose([{"type": "image_url", "image_url": {"url": image_url}}],
                   player_history, prompt=_PROMPT + _VISION_EXPLORATION, endpoint=endpoint,
                   model=model, timeout=timeout, vision=True, menu=menu)


def choose_action_from_text(
    screen_text: str,
    player_history: list[dict],
    *,
    endpoint: str,
    model: str,
    timeout: float,
) -> dict:
    """Choose an action using only current visible OCR text and player history."""
    if not isinstance(screen_text, str) or len(screen_text) > _MAX_SCREEN_TEXT:
        raise CampaignModelError("model input must be a bounded screen text string")
    prompt = _PROMPT.replace(
        "current screenshot", "current visible screen transcription"
    ) + (" The transcription is OCR and may contain errors. You cannot see "
         "graphics or know the position of objects from OCR alone. When no "
         "text is legible, do not invent screen words. You may choose neutral "
         "to wait for a legible screen.")
    observation = ("Current visible screen text: " + json.dumps(screen_text)
                   if screen_text.strip() else "No legible text in the current screen.")
    return _choose([{"type": "text", "text": observation}], player_history, prompt=prompt,
                   endpoint=endpoint, model=model, timeout=timeout)
