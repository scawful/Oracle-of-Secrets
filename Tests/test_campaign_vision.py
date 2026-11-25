"""Synthetic screen-only checks for visual goal reuse and navigation."""

from __future__ import annotations

from io import BytesIO
import json
import random
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

import sys as _sys
from pathlib import Path as _Path
_REPO_ROOT = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)  # allow `python3 Tests/<file>.py` as well as -m unittest
from Scripts.QA import campaign_vision as vision
from Scripts.QA.campaign_model import CampaignModelError


def point(x, y):
    return [round(x * 100 / 255), round(y * 100 / 223)]


def screen(*, actor=(104, 132), animation=False, camera=(0, 0)):
    rng = random.Random(12)
    frame = Image.new("RGB", (256, 224))
    paint = ImageDraw.Draw(frame)
    dx, dy = camera
    for y in range(-16, 240, 8):
        for x in range(-16, 272, 8):
            value = rng.randrange(35, 165)
            paint.rectangle((x + dx, y + dy, x + dx + 7, y + dy + 7),
                            fill=(value, value, value))
    if animation:
        paint.rectangle((12, 175, 39, 203), fill=(70, 0, 210))
    x, y = actor
    paint.rectangle((x-4, y-13, x+4, y-9), fill=(255, 244, 14))
    paint.rectangle((x-5, y-8, x+4, y-3), fill=(9, 255, 92))
    paint.rectangle((x-6, y-5, x-3, y), fill=(22, 51, 228))
    png = BytesIO()
    frame.save(png, format="PNG")
    return png.getvalue()


def goal(kind="door", player=(104, 132), target=(104, 32), button="neutral"):
    return {"kind": kind, "player": point(*player), "target": point(*target),
            "button": button, "label": "visible landmark", "cue": "A distinctive feature is visible."}


class VisionNavigationTest(unittest.TestCase):
    def navigate(self, frame, state=None, **kwargs):
        return vision.navigate(frame, [], state, endpoint="http://localhost/v1",
                               model="fixture", timeout=1, **kwargs)

    def test_continues_a_visible_doorway_goal_without_more_model_calls(self):
        with patch.object(vision, "select_goal", return_value=goal()) as choose:
            first, state = self.navigate(screen())
            state = json.loads(json.dumps(state))
            second, state = self.navigate(screen(actor=(104, 118)), state)
            third, state = self.navigate(screen(actor=(104, 104)), state)
        self.assertEqual([first["action"], second["action"], third["action"]], ["up"] * 3)
        self.assertEqual(state["feedback"], "player_or_camera_displacement")
        self.assertEqual(choose.call_count, 1)

    def test_doorway_threshold_commits_to_crossing_after_reaching_anchor(self):
        with patch.object(vision, "select_goal", return_value=goal(
                player=(104, 132), target=(104, 159))) as choose:
            _, state = self.navigate(screen())
            first, state = self.navigate(screen(actor=(104, 152)), state)
            after, state = self.navigate(screen(actor=(104, 169)), state)
        self.assertEqual(first["action"], "down")
        self.assertEqual(after["action"], "down")
        self.assertEqual(state["crossing"], "down")
        self.assertEqual(choose.call_count, 1)

    def test_stationary_player_with_scenery_animation_tries_another_direction(self):
        with patch.object(vision, "select_goal", return_value=goal(target=(160, 132))) as choose:
            first, state = self.navigate(screen())
            second, state = self.navigate(screen(animation=True), state)
        self.assertEqual(first["action"], "right")
        self.assertNotEqual(second["action"], "right")
        self.assertEqual(state["blocked"], ["right"])
        self.assertEqual(state["feedback"], "no_directional_progress")
        self.assertIn("may move", second["expectation"])
        self.assertEqual(choose.call_count, 1)

    def test_camera_shift_moves_landmark_and_preserves_goal(self):
        with patch.object(vision, "select_goal", return_value=goal(target=(168, 132))) as choose:
            _, state = self.navigate(screen())
            original_target = state["target"]
            move, state = self.navigate(screen(camera=(-8, 0)), state)
        self.assertEqual(move["action"], "right")
        self.assertEqual(state["target"], [original_target[0] - 8, original_target[1]])
        self.assertEqual(state["feedback"], "player_or_camera_displacement")
        self.assertEqual(choose.call_count, 1)

    def test_adjacent_sign_and_visible_tool_use_correct_button(self):
        for kind, button, expected in (("talk", "a", "interact"), ("tool", "y", "equipped tool")):
            with self.subTest(kind=kind), patch.object(
                    vision, "select_goal", return_value=goal(kind, target=(104, 122), button=button)):
                face, state = self.navigate(screen())
                self.assertEqual(face["action"], "up")
                action, _ = self.navigate(screen(), state)
                self.assertEqual(action["action"], button)
                self.assertIn(expected, action["expectation"])

    def test_replans_when_attempts_in_several_directions_do_not_move_player(self):
        with patch.object(vision, "select_goal", side_effect=[
            goal(target=(160, 132)), goal(target=(104, 176)),
        ]) as choose:
            _, state = self.navigate(screen())
            for _ in range(3):
                action, state = self.navigate(screen(animation=True), state)
        self.assertEqual(action["action"], "down")
        self.assertEqual(choose.call_count, 2)
        self.assertEqual(choose.call_args.kwargs["previous"], "visible landmark")

    def test_waits_for_a_black_transition_without_consulting_the_model(self):
        frame = BytesIO()
        Image.new("RGB", (256, 224)).save(frame, format="PNG")
        with patch.object(vision, "select_goal") as choose:
            result, state = self.navigate(frame.getvalue())
        self.assertEqual(result["action"], "neutral")
        self.assertEqual(state["feedback"], "dark_transition")
        choose.assert_not_called()

    def test_planner_does_not_request_hidden_state_and_validates_geometry(self):
        valid = goal()
        with patch.object(vision, "chat_json", return_value=valid) as chat:
            vision.select_goal(screen(), [{"cue": "yellow doorway", "wram": "hidden"}],
                               endpoint="local", model="fixture", timeout=1, objective="Find a door")
        messages = chat.call_args.args[0]
        self.assertNotIn("hidden", messages[1]["content"][0]["text"])
        self.assertIn("Find a door", messages[0]["content"])
        self.assertTrue(chat.call_args.kwargs["allow_reasoning_json"])
        properties = chat.call_args.kwargs["schema"]["properties"]
        self.assertEqual(properties["player"]["items"]["maximum"], 100)
        self.assertEqual(properties["cue"]["maxLength"], 120)

    def test_invalid_model_goals_report_failed_fields_without_model_text(self):
        valid = goal()
        cases = [
            ({**valid, "player": [999, 0]}, "player coordinates"),
            ({**valid, "target": [-1, -1]}, "target coordinates"),
            ({**valid, "kind": "secret bad kind"}, "kind"),
            ({**valid, "kind": "talk", "button": "b"}, "button for kind"),
            ({**valid, "cue": "secret text" * 20}, "cue"),
            ({**valid, "extra": "secret text"}, "field set"),
        ]
        for invalid, field in cases:
            with self.subTest(field=field), patch.object(vision, "chat_json", return_value=invalid):
                with self.assertRaisesRegex(CampaignModelError, f"invalid visual goal.*{field}") as raised:
                    vision.select_goal(screen(), [], endpoint="local", model="fixture", timeout=1)
                self.assertNotIn("secret", str(raised.exception))
