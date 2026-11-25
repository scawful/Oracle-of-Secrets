"""Exercise the local planner over loopback without starting a model."""

from __future__ import annotations

import base64
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import time
import unittest
from unittest.mock import patch

from PIL import Image

import sys as _sys
from pathlib import Path as _Path
_REPO_ROOT = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)  # allow `python3 Tests/<file>.py` as well as -m unittest
from Scripts.QA.campaign_model import (
    ACTIONS, CampaignModelError, chat_json, choose_action, choose_action_from_text,
)

_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAF"
    "gAI/ScLbtAAAAABJRU5ErkJggg=="
)
_DECISION = {"action": "up", "expectation": "I move closer to the doorway.",
             "cue": "An open doorway is above me."}


def _completion(decision, finish_reason="stop"):
    return json.dumps({"choices": [{"finish_reason": finish_reason, "message": {
        "content": json.dumps(decision),
    }}]}).encode()


class CampaignModelTest(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.status = 200
        self.body = _completion(_DECISION)
        self.trickle = False
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                request = self.rfile.read(int(self.headers["Content-Length"]))
                fixture.requests.append((self.path, json.loads(request)))
                self.send_response(fixture.status)
                if fixture.status == 302:
                    self.send_header("Location", "/v1/chat/completions")
                self.send_header("Content-Length", str(len(fixture.body)))
                self.end_headers()
                try:
                    if fixture.trickle:
                        for value in fixture.body:
                            self.wfile.write(bytes([value]))
                            self.wfile.flush()
                            time.sleep(0.05)
                    else:
                        self.wfile.write(fixture.body)
                except OSError:
                    pass

            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.endpoint = f"http://localhost:{self.server.server_port}/v1"

    def decide(self, history=None, *, endpoint=None, timeout=3):
        return choose_action(_PNG, [] if history is None else history,
                             endpoint=endpoint or self.endpoint, model="fixture-vision",
                             timeout=timeout)

    def test_sends_only_the_frame_and_bounded_visible_history(self):
        history = [{"action": "b", "cue": f"Seen {i}", "rom_path": "private",
                    "wram": {"room": 42}} for i in range(16)]
        with patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:1", "no_proxy": ""}):
            self.assertEqual(self.decide(history), _DECISION)
        path, request = self.requests[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(request["model"], "fixture-vision")
        self.assertEqual(request["response_format"]["json_schema"]["schema"]["properties"]
                         ["action"]["enum"], list(ACTIONS))
        parts = request["messages"][1]["content"]
        visible = json.loads(parts[0]["text"].removeprefix("Player-visible history: "))
        self.assertEqual(visible, [{"action": "b", "cue": f"Seen {i}"} for i in range(4, 16)])
        self.assertEqual(parts[1]["image_url"]["url"], "data:image/png;base64,"
                         + base64.b64encode(_PNG).decode())

    def test_unchanged_repeated_direction_leaves_other_actions_to_the_model(self):
        history = [{"action": "right"}, {"action": "right",
                   "visible_outcome": "No visible pixels changed between the sampled screenshots."}]
        self.assertEqual(self.decide(history)["action"], "up")
        request = self.requests[-1][1]
        actions = request["response_format"]["json_schema"]["schema"]["properties"]["action"]["enum"]
        self.assertEqual(actions, [key for key in ACTIONS if key != "right"])
        self.body = _completion(dict(_DECISION, action="right"))
        with self.assertRaisesRegex(CampaignModelError, "valid controller decision"):
            self.decide(history)
        history[-1]["visible_outcome"] = "40 visible pixels changed between samples."
        self.assertEqual(self.decide(history)["action"], "right")

    def test_menu_choice_records_both_intent_and_physical_button(self):
        for choice, button in (("select_highlighted_file", "start"), ("press_select_button", "select"),
                               ("enter_highlighted_letter", "a"), ("finish_name", "start"),
                               ("advance_dialogue", "a")):
            self.body = _completion(dict(_DECISION, action=choice))
            with self.subTest(choice=choice):
                self.assertEqual(self.decide(), dict(_DECISION, action=button, controller_intent=choice))

    def test_black_game_frame_releases_buttons_without_inference(self):
        png = io.BytesIO()
        Image.new("RGB", (256, 224)).save(png, format="PNG")
        decision = choose_action(png.getvalue(), [], endpoint=self.endpoint, model="fixture", timeout=1)
        self.assertEqual(decision["controller_intent"], "wait_for_picture")
        self.assertEqual(decision["action"], "neutral")
        self.assertFalse(self.requests)

    def test_recognized_menu_performs_the_named_input_without_inference(self):
        with patch("Scripts.QA.campaign_model.visible_controls",
                   return_value=("REGISTER YOUR NAME, empty name field", ("enter_highlighted_letter",))):
            decision = self.decide()
        self.assertEqual((decision["action"], decision["input_source"]), ("a", "menu_helper"))
        self.assertFalse(self.requests)

    def test_copy_and_erase_rows_do_not_offer_confirm(self):
        with patch("Scripts.QA.campaign_model.visible_controls",
                   return_value=("PLAYER SELECT, cursor outside the numbered files", ("up", "down", "neutral"))):
            self.body = _completion(dict(_DECISION, action="select_highlighted_file"))
            with self.assertRaisesRegex(CampaignModelError, "valid controller decision"):
                self.decide()
            options = self.requests[0][1]["response_format"]["json_schema"]["schema"]["properties"]["action"]
            self.assertEqual(options["enum"], ["up", "down", "neutral"])

    def test_repeated_waits_do_not_echo_an_old_blank_screen_claim(self):
        self.decide([{"action": "neutral", "cue": "Blank screen", "visible_outcome": "100 pixels changed."}] * 2)
        message = self.requests[-1][1]["messages"][1]["content"][0]["text"]
        self.assertNotIn("Blank screen", message)
        self.assertIn("100 pixels changed.", message)

    def test_rejects_nonloopback_or_ambiguous_endpoint(self):
        for endpoint in ("http://example.com/v1", "http://localhost.example.com/v1",
                         "http://10.0.0.1/v1", "http://user@127.0.0.1/v1",
                         "https://127.0.0.1/v1", "http://localhost/v1?x=1",
                         "http://localhost/api/chat"):
            with self.subTest(endpoint=endpoint), self.assertRaisesRegex(
                    CampaignModelError, "HTTP loopback"):
                self.decide(endpoint=endpoint)
        self.assertEqual(self.requests, [])

    def test_refuses_redirect_without_sending_a_second_request(self):
        self.status = 302
        with self.assertRaisesRegex(CampaignModelError, "HTTP 302"):
            self.decide()
        self.assertEqual(len(self.requests), 1)

    def test_rejects_missing_invalid_or_truncated_decisions(self):
        for body in (b"not json", b'{"choices":[]}', _completion({"action": "up"}),
                     _completion(dict(_DECISION, action="a+b")),
                     _completion(dict(_DECISION, expectation=" ")),
                     _completion(dict(_DECISION, hidden_route="somewhere")),
                     _completion(_DECISION, "length"),
                     b'{"choices":[{"message":{"content":"{\"action\":\"a\",\"action\":\"b\"}"}}]}'):
            self.body = body
            with self.subTest(body=body), self.assertRaisesRegex(
                    CampaignModelError, "valid controller decision|complete JSON object"):
                self.decide()

    def test_rejects_oversize_response(self):
        self.body = b"x" * (64 * 1024 + 1)
        with self.assertRaisesRegex(CampaignModelError, "size limit"):
            self.decide()

    def test_trickling_server_cannot_extend_the_request_deadline(self):
        self.trickle = True
        self.body = b"x" * 100
        started = time.monotonic()
        with self.assertRaisesRegex(CampaignModelError, "timed out"):
            self.decide(timeout=0.3)
        self.assertLess(time.monotonic() - started, 2)

    def test_text_choice_has_no_image_or_unseen_state(self):
        self.body = _completion({"action": "a", "expectation": "The selection opens.",
                                 "cue": "The title menu says PRESS A."})
        args = {"endpoint": self.endpoint, "model": "local-text", "timeout": 3}
        decision = choose_action_from_text(
            "PRESS A", [{"action": "neutral", "room": "hidden"}], **args)
        self.assertEqual(decision["action"], "a")
        messages = self.requests[0][1]["messages"]
        self.assertIn("visible screen transcription", messages[0]["content"])
        self.assertNotIn("visible open ground", messages[0]["content"])
        self.assertEqual(messages[1]["content"], [
            {"type": "text", "text": 'Player-visible history: [{"action": "neutral"}]'},
            {"type": "text", "text": 'Current visible screen text: "PRESS A"'},
        ])

    def test_visual_play_requests_exploration_without_disabling_waits(self):
        self.decide([{"action": "neutral", "cue": "The room looks quiet."}])
        prompt = self.requests[0][1]["messages"][0]["content"]
        self.assertIn("try a directional move", prompt)
        self.assertIn("after waiting, try a move", prompt)
        self.assertIn("Waiting with neutral is appropriate during a fade", prompt)

    def test_empty_ocr_is_an_observation(self):
        self.body = _completion({"action": "neutral", "expectation": "Legible text may appear.",
                                 "cue": "No legible text in the current screen."})
        args = {"endpoint": self.endpoint, "model": "local-text", "timeout": 3}
        self.assertEqual(choose_action_from_text("", [], **args)["action"], "neutral")
        messages = self.requests[0][1]["messages"]
        self.assertIn("do not invent screen words", messages[0]["content"])
        self.assertEqual(messages[1]["content"][1]["text"],
                         "No legible text in the current screen.")
        with self.assertRaisesRegex(CampaignModelError, "screen text string"):
            choose_action_from_text(None, [], **args)
        self.assertEqual(len(self.requests), 1)

    def test_generic_chat_requires_a_json_object(self):
        self.body = _completion({"verdict": "visible"})
        args = {"endpoint": self.endpoint, "model": "local-text", "timeout": 3}
        messages = [{"role": "user", "content": "Return a JSON verdict."}]
        self.assertEqual(chat_json(messages, **args), {"verdict": "visible"})
        self.body = _completion(["invalid"])
        with self.assertRaisesRegex(CampaignModelError, "complete JSON object"):
            chat_json(messages, **args)

    def test_reasoning_json_fallback_is_explicit_and_accepts_only_one_object(self):
        def envelope(content):
            return json.dumps({"choices": [{"finish_reason": "stop", "message": {
                "content": "", "reasoning_content": content,
            }}]}).encode()

        kwargs = {"endpoint": self.endpoint, "model": "fixture", "timeout": 3,
                  "schema": {"type": "object"}}
        messages = [{"role": "user", "content": "Return one JSON object."}]
        self.body = envelope('{"answer":"yes"}')
        with self.assertRaisesRegex(CampaignModelError, "complete JSON object"):
            chat_json(messages, **kwargs)
        self.assertEqual(chat_json(messages, **kwargs, allow_reasoning_json=True),
                         {"answer": "yes"})
        self.body = envelope('Reasoning prose {"answer":"yes"}')
        with self.assertRaisesRegex(CampaignModelError, "complete JSON object"):
            chat_json(messages, **kwargs, allow_reasoning_json=True)

    def test_rejects_bad_screenshot_and_timeout_before_request(self):
        with self.assertRaisesRegex(CampaignModelError, "PNG"):
            choose_action(b"not a png", [], endpoint=self.endpoint, model="fixture", timeout=3)
        with self.assertRaisesRegex(CampaignModelError, "finite and positive"):
            self.decide(timeout=float("inf"))
        self.assertEqual(self.requests, [])
