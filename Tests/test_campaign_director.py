"""Behavior of the campaign's normal controller entry points and replay boundaries."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_director as director
import campaign_play as play
import campaign_series as series


class DirectorTest(unittest.TestCase):
    def config(self, **updates):
        return {"mode": "informed", "until": "credits", "route": [], "objective": "",
                "profile": "average", "finish_on_route": False, **updates}

    def floor(self, **updates):
        state = {"module": 9, "sub": 0, "bright_q": 15, "indoors": 0, "room": 0x104,
                 "area": 0x33, "x": 1976, "y": 3605, "msg_sub": 0, "game_state": 0,
                 "saved_world": 0, "message": 0, "crystals": 0}
        return {"state": {**state, **updates},
                "observer": {"flags": {"follower": 1, "part00": 0x10}, "inventory": {}}}

    def test_stops_require_actual_scene_and_village_checkpoint(self):
        outside = self.floor()
        self.assertFalse(director.reached("room:0x104", outside))
        self.assertTrue(director.reached("impa", outside))
        fade = self.floor(module=7, bright_q=5, indoors=1, room=0xFE)
        fade["observer"]["flags"]["part00"] |= 2
        self.assertFalse(director.reached("village-hole", fade))
        fade["state"]["bright_q"] = 15
        self.assertTrue(director.reached("village-hole", fade))
        self.assertFalse(director.reached("credits", fade))
        self.assertTrue(director.reached("credits", self.floor(module=0x1A, sub=0x26)))

    def test_dungeon_stop_checks_compiled_entrance_and_settled_room(self):
        sample = self.floor(module=7, indoors=1, room=0x90)
        binding = {"fixture_room": 0x90, "entrance": 0x29}
        sample["observer"]["flags"]["entrance"] = 0x28
        self.assertFalse(director.reached("stop:D8", sample, stop=binding))
        sample["observer"]["flags"]["entrance"] = 0x29
        self.assertTrue(director.reached("stop:D8", sample, stop=binding))

    def test_docks_exit_requires_follower_checkpoint_and_last_cave_room(self):
        sample = self.floor(area=0x30, room=0xFD)
        self.assertFalse(director.reached("docks-exit", sample))
        sample["observer"]["flags"]["part00"] |= 2
        self.assertTrue(director.reached("docks-exit", sample))
        for key, invalid in (("room", 0xFE), ("area", 0x23), ("sub", 8), ("indoors", 1)):
            with self.subTest(key=key), patch.dict(sample["state"], {key: invalid}):
                self.assertFalse(director.reached("docks-exit", sample))
        sample["observer"]["flags"]["follower"] = 0
        self.assertFalse(director.reached("docks-exit", sample))

    def test_explicit_goal_survives_route_end(self):
        route = [{"kind": "waypoint", "x": 0, "y": 0}]
        player = director.CampaignDirector(self.config(route=route), {"route_index": 1})
        self.assertIsNone(player.milestone(self.floor()))
        player.config["finish_on_route"] = True
        self.assertEqual(player.milestone(self.floor())["reason"], "route_complete")

    def test_boat_milestone_needs_the_observed_jump_and_the_lower_pier(self):
        player = director.CampaignDirector(self.config(until="boat-landing"), {})
        shore = self.floor(area=0x30, room=0xE9, x=777, y=3396)
        self.assertIsNone(player.milestone(shore))
        player.memory["east_rail"] = {"complete": True}
        self.assertEqual(player.milestone(shore)["reason"], "boat-landing")
        shore["state"]["x"] = 696
        self.assertIsNone(player.milestone(shore))

    def test_blind_boat_milestone_can_be_checked_from_observer_only(self):
        player = director.CampaignDirector(self.config(mode="first-time", until="boat-landing"), {})
        sample = self.floor(area=0x30, room=0xE9, x=725, y=3371)
        flags = sample["observer"]["flags"]
        flags["link_state"] = 0
        self.assertIsNone(player.milestone(sample))
        sample["state"].update(x=740, y=3396)
        flags["link_state"] = 12
        self.assertIsNone(player.milestone(sample))
        sample["state"]["x"] = 777
        flags["link_state"] = 0
        self.assertEqual(player.milestone(sample)["reason"], "boat-landing")

    def test_abyss_requires_arrival_as_well_as_the_warp_flags(self):
        sample = self.floor(area=0x80, game_state=2, saved_world=0x40)
        sample["observer"]["flags"].update(story2=0x94, follower=0)
        self.assertFalse(director.reached("abyss", sample))
        sample["state"]["area"] = 0x40
        self.assertTrue(director.reached("abyss", sample))
        sample["state"]["sub"] = 8
        self.assertFalse(director.reached("abyss", sample))

    def test_death_discards_controls_that_assumed_the_previous_room(self):
        memory = {"docks_passage": {"leg": 0xFD, "point": 9}, "recovery": {"inputs": ["left"]}}
        player = director.CampaignDirector(self.config(), memory)
        pick = player.informed(None, self.floor(module=0x12), b"", [], 32, 2)
        self.assertEqual(pick["skill"], "continue")
        self.assertNotIn("docks_passage", memory)
        self.assertNotIn("recovery", memory)

    def test_owl_route_resumes_before_an_old_visual_detour(self):
        memory = {"visual_detour": {"remaining": 4}, "visual_errors": 3}
        player = director.CampaignDirector(self.config(until="stop:s0"), memory)
        sample = self.floor(area=0x40, game_state=2, saved_world=0x40)
        sample["observer"]["flags"].update(follower=0, eon_owl=1)
        route_control = director.control("down", "descend pyramid", "The owl spoke.", "Reach the lower path.")
        with patch.object(director, "origins_approach", return_value=route_control) as approach:
            self.assertEqual(player.informed(Mock(), sample, b"", [], 20, 1), route_control)
            approach.assert_called_once()
        self.assertNotIn("visual_detour", memory)
        self.assertNotIn("visual_errors", memory)

    def test_repeated_dialogue_frames_count_as_a_single_opening(self):
        player = director.CampaignDirector(self.config(), {})
        sample = self.floor()["state"]
        for _ in range(25):
            player.note_dialogue(sample, {})
        self.assertEqual(len(player.memory["dialogue_starts"]), 1)
        for _ in range(3):
            player.memory.pop("active_line")
            player.note_dialogue(sample, {})
        self.assertIn("dialogue_cycle", player.memory)

    def test_earned_pearl_route_finishes_receipt_before_generic_dialogue(self):
        memory = {"visual_detour": {"remaining": 3}, "origins_pearl": {"stage": 6}}
        player = director.CampaignDirector(self.config(until="stop:D1"), memory)
        sample = self.floor(indoors=1, room=5, game_state=2, module=0x0E, msg_sub=2)
        sample["observer"]["flags"].update(follower=0, eon_owl=1)
        move = director.control("neutral", "seek the Moon Pearl", "The chest opened.", "Finish the receipt.")
        with patch.object(director, "origins_pearl", return_value=move) as pearl:
            self.assertEqual(player.informed(Mock(), sample, b"", [], 20, 1), move)
            self.assertIs(pearl.call_args.args[2], memory["origins_pearl"])
        self.assertNotIn("visual_detour", memory)

    def test_shrine_exit_requires_the_pearl_and_the_matching_exterior(self):
        sample = self.floor(area=0x40, room=5, x=200, y=235)
        sample["observer"]["flags"]["entrance"] = 0x76
        self.assertFalse(director.reached("origins-exit", sample))
        sample["observer"]["inventory"]["moon_pearl"] = 1
        self.assertTrue(director.reached("origins-exit", sample))
        sample["state"]["room"] = 0xF7
        self.assertFalse(director.reached("origins-exit", sample))

    def test_forest_owl_requires_a_settled_second_conversation(self):
        sample = self.floor(area=0x58, saved_world=0x40, game_state=2)
        sample["observer"]["inventory"]["moon_pearl"] = 1
        self.assertTrue(director.reached("forest-of-dreams", sample))
        sample["state"]["area"] = 0x50
        sample["observer"]["flags"]["eon_owl"] = 1
        self.assertFalse(director.reached("forest-owl", sample))
        sample["observer"]["flags"]["eon_owl"] = 3
        sample["state"]["msg_sub"] = 1
        self.assertFalse(director.reached("forest-owl", sample))
        sample["state"]["msg_sub"] = 0
        self.assertTrue(director.reached("forest-owl", sample))

    def test_kalyxo_return_requires_gear_and_settled_light_world_landing(self):
        sample = self.floor(area=0x2A, saved_world=0, x=1328, y=2755, game_state=2)
        sample["observer"].update(flags={"eon_owl": 3}, inventory={"moon_pearl": 1, "sword": 1})
        self.assertFalse(director.reached("kalyxo-return", sample))
        sample["observer"]["inventory"]["shield"] = 1
        self.assertTrue(director.reached("kalyxo-return", sample))
        sample["state"]["saved_world"] = 0x40
        self.assertFalse(director.reached("kalyxo-return", sample))

    def test_only_the_western_light_world_grove_uses_its_south_exit(self):
        player = director.CampaignDirector(self.config(), {})
        atlas = player._atlas = Mock()
        atlas.entrances.return_value = [{"area": 0x2A, "room": 0x4A}]
        atlas.available_entrances.return_value = []
        atlas.world_entrances.return_value = []
        runtime = Mock(rom_sha256=next(iter(director.HARBOR_R7_ROMS)))
        state = self.floor(area=0x80, room=0x180, x=113, saved_world=0)["state"]
        with patch.object(player, "next_area", return_value=None):
            self.assertEqual(player.destination(runtime, state, "area", 0x2A)["direction"], "down")
            self.assertEqual(player.destination(runtime, state, "room", 0x4A)["destination"]["area"], 0x2A)
            for change in ({"room": 0x104}, {"x": 256}, {"saved_world": 0x40}, {"area": 0x81}):
                with self.subTest(change=change):
                    self.assertIsNone(player.destination(runtime, {**state, **change}, "area", 0x2A))
            self.assertIsNone(player.destination(runtime, state, "area", 0x58))
            atlas.available_entrances.return_value = [{"room": 0x4A}]
            self.assertIsNone(player.destination(runtime, state, "room", 0x4A))
            runtime.rom_sha256 = "other cartridge"
            self.assertIsNone(player.destination(runtime, state, "area", 0x2A))

    def test_maku_briefing_owns_dialogue_and_checks_delayed_reward(self):
        memory = {"maku_briefing": {"stage": 2}}
        player = director.CampaignDirector(self.config(until="maku-briefing"), memory)
        sample = self.floor(area=0x80, module=0x0E, sub=2, game_state=2, msg_sub=1)
        sample["observer"].update(flags={"maku_tree": 1, "story": 2, "map_icon": 1, "eon_owl": 3},
                                  inventory={"moon_pearl": 1, "sword": 1, "shield": 1})
        self.assertIsNone(player.milestone(sample))
        cue = director.control("a", "read the Maku briefing", "The tree is speaking.", "Advance the text.")
        with patch.object(director, "maku_briefing", return_value=cue) as brief:
            self.assertEqual(player.informed(Mock(), sample, b"", [], 24, 1), cue)
            self.assertIs(brief.call_args.args[2], memory["maku_briefing"])
        sample["state"].update(module=9, sub=0, msg_sub=0)
        self.assertIsNone(player.milestone(sample))
        def finish(runtime, state, live, remaining_frames):
            live["complete"] = True
        with patch.object(director, "maku_briefing", side_effect=finish):
            self.assertEqual(player.informed(Mock(), sample, b"", [], 24, 1)["reason"], "maku-briefing")
        self.assertEqual(player.milestone(sample)["reason"], "maku-briefing")

    def test_blind_maku_observer_waits_for_continuous_settled_control(self):
        player = director.CampaignDirector(self.config(mode="first-time", until="maku-briefing"), {})
        sample = self.floor(area=0x80, game_state=2)
        sample["observer"]["flags"].update(maku_tree=1, story=2, map_icon=1)
        for frame, msg_sub in ((100, 0), (219, 0), (220, 1), (240, 0), (359, 0)):
            sample.update(timeline_frame=frame)
            sample["state"]["msg_sub"] = msg_sub
            self.assertIsNone(player.milestone(sample))
        sample.update(timeline_frame=360)
        self.assertEqual(player.milestone(sample)["reason"], "maku-briefing")
        sample["observer"]["flags"]["map_icon"] = 0
        self.assertIsNone(player.milestone(sample))

    def test_live_recovery_tries_other_directions_and_stops_at_enclosed_contact(self):
        player = director.CampaignDirector(self.config(), {})
        observed = {"module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0, "indoors": 0,
                    "area": 0x33, "room": 0, "x": 80, "y": 80}
        goal = {"x": 180, "y": 80}
        with patch.object(director, "snapshot", return_value=observed):
            picks = [player.try_recovery(None, observed, goal, "leave the house", 10, 1) for _ in range(4)]
        self.assertEqual([p["action"] for p in picks[:3]], ["down", "up", "left"])
        self.assertIsNone(picks[3])
        self.assertEqual(player.memory["motor"]["pending"]["purpose"], "live_collision_detour")

    def test_soaring_requires_learned_song_picker_and_released_destination(self):
        from campaign_soaring import next_input, validate_goal
        validate_goal({"kind": "fly", "origin": "royal-garrison", "destination": "sky-spire"})
        with self.assertRaises(ValueError):
            validate_goal({"kind": "fly", "origin": "royal-garrison", "destination": "other"})
        values = {0x7EF34C: 6, 0x7EF3B1: 0x80, 0x7EF3B2: 0xA5, 0x7E030F: 3, 0x7E0202: 0x0D}
        runtime = Mock(spec=["u8"])
        runtime.u8.side_effect = lambda address: values.get(address, 0)
        state = {"indoors": 0, "area": 0x83, "module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0}
        memory = {}
        def step():
            return next_input(runtime, state, memory, 12)
        self.assertEqual(step()["status"], "blocked")  # SongBits overrides the legacy level.
        values[0x7EF3B1] |= 4
        values[0x7EF3B2] = 0
        self.assertEqual(step()["status"], "blocked")
        values[0x7EF3B2] = 0xA5
        self.assertEqual(step()["action"], "y")
        values[0x7E02DA] = 1
        self.assertEqual(step()["action"], "neutral")
        state.update(module=0x0E, sub=0x0A)
        values.update({0x7E0200: 5, 0x7EC13D: 2, 0x7E1AF0: 2})
        self.assertEqual(step()["action"], "right")
        values[0x7E1AF0] = 7
        self.assertEqual(step()["action"], "a")
        state.update(module=9, sub=0, area=0x8C)
        self.assertEqual(step()["action"], "neutral")  # Still carried by the bird.
        values[0x7E02DA] = 0
        self.assertEqual(step()["status"], "reached")

    def test_response_profiles_preserve_uninterrupted_ledge_holds(self):
        drop = director.control("down", "village ledge drop", "ledge", "jump", 328, 0)
        for profile in director.PROFILES:
            self.assertEqual(director.timing(drop, profile, {}, 330)["hold_frames"], 328)
        walk = director.control("right", "walk", "path", "move", 12, 2)
        self.assertEqual(director.timing(walk, "careful", {}, 100)["hold_frames"], 6)
        self.assertEqual(director.timing(walk, "sloppy", {"directional_decisions": 5}, 16),
                         {"button": "right", "hold_frames": 15, "release_frames": 1})

    def test_blind_model_failure_reobserves_then_keeps_a_blocked_receipt(self):
        player = director.CampaignDirector(self.config(mode="first-time"), {})
        with (patch.object(director, "visible_controls", return_value=None),
              patch("campaign_vision.navigate", side_effect=director.CampaignModelError("invalid visual goal")) as read):
            picks = [player.vision(b"frame", [], 0.1, "") for _ in range(3)]
        self.assertEqual([p.get("action") for p in picks], ["neutral", "neutral", None])
        self.assertEqual(picks[-1]["status"], "blocked")
        self.assertEqual(read.call_args.args[:2], (b"frame", []))
        self.assertNotIn("observer", read.call_args.kwargs)

    def test_matching_pictures_share_storage_but_have_separate_frame_numbers(self):
        runtime = Mock(frames_run=1)
        runtime.probe.return_value = dict.fromkeys(play.STATE_KEYS, 0)
        runtime.u8.return_value = 0
        runtime.screenshot_rgba.return_value = b"\x00\x00\x00\xff" * (224*256)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out/"frames").mkdir()
            pictures = {}
            a = play.capture(runtime, out, "one", 40, pictures=pictures)
            runtime.frames_run = 2
            b = play.capture(runtime, out, "two", 40, pictures=pictures)
            self.assertEqual(a["image"], b["image"])
            self.assertEqual((a["timeline_frame"], b["timeline_frame"]), (41, 42))
            self.assertEqual(len(list((out/"frames").iterdir())), 1)

    def test_pinned_rom_and_series_continuation_validate_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cart = root/"tiny.sfc"
            cart.write_bytes(b"two private bytes")
            digest = hashlib.sha256(cart.read_bytes()).hexdigest()
            binding = root/"config.json"
            binding.write_text(json.dumps({"main_test_rom": str(cart), "main_test_rom_sha256": digest,
                                          "main_test_pin": {"rom_path": str(cart), "rom_hash": digest}}))
            self.assertEqual(series.bound_rom(binding), (cart, digest))
            cart.write_bytes(b"different")
            with self.assertRaisesRegex(ValueError, "digest"):
                series.bound_rom(binding)
            output = root/"series"
            output.mkdir()
            manifest = output/"series.json"
            manifest.write_text(json.dumps({"schema":"oracle.campaign-series.v1", "resume_receipt":"../config.json"}))
            with self.assertRaisesRegex(ValueError, "inside"):
                series.resume_receipt(manifest)


if __name__ == "__main__":
    unittest.main()
