"""Regression coverage for Minish-only terrain and the three same-map crossings."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_woods as woods
from campaign_director import CampaignDirector, parse_target
from campaign_progression import OBSERVER_SCHEMA, observed_changes


def capture(area=0x29, *, combo=0, form=5, sub=0):
    return {"observer": {"schema": OBSERVER_SCHEMA, "flags": {"current_form": form, "woods_combo": combo,
                                                              "maku_tree": 1}},
            "state": {"area": area, "indoors": 0, "module": 9, "sub": sub, "bright_q": 15,
                      "room": 0x104, "saved_world": 0, "game_state": 2, "crystals": 0, "x": 0, "y": 0}}


class WoodsTests(unittest.TestCase):
    def test_exit_requires_prior_minish_stage_three_and_a_settled_real_west_arrival(self):
        policy = CampaignDirector({}, {})
        check = lambda sample: policy.target_reached("woods:exit", sample)
        self.assertFalse(check(capture(0x28)))
        self.assertFalse(check(capture(combo=3, form=0)))
        self.assertFalse(check(capture(0x28)))
        self.assertFalse(check(capture(combo=3)))
        self.assertFalse(check(capture(sub=4)))  # Counter clears while scrolling.
        self.assertFalse(check(capture(0x28, sub=3)))
        self.assertTrue(check(capture(0x28)))
        self.assertFalse(check(capture(0x2A)))
        self.assertFalse(check(capture(0x28)))
        self.assertFalse(check(capture(combo=3)))
        self.assertFalse(check(capture(combo=0)))  # Wrong turn returned to $29.
        self.assertFalse(check(capture(0x28)))

    def test_intermediate_bookmarks_require_settled_minish_self_loop(self):
        policy = CampaignDirector({}, {})
        for label, counter in woods.INTERMEDIATE_EXITS.items():
            objective = "woods:" + label
            self.assertEqual(parse_target(objective), ("woods", label))
            self.assertTrue(policy.target_reached(objective, capture(combo=counter)))
            self.assertFalse(policy.target_reached(objective, capture(combo=counter, sub=1)))
            self.assertFalse(policy.target_reached(objective, capture(combo=counter, form=0)))
        with self.assertRaises(ValueError):
            parse_target("woods:east")

    def test_profile_stays_on_verified_rom_and_the_earned_first_visit(self):
        sample = capture()
        state, flags = sample["state"], sample["observer"]["flags"]
        check = lambda rom, state, flags, target: woods.first_visit(rom, state, flags, target)
        self.assertTrue(check(woods.HARBOR_MAKU_SHA256, state, flags, ("stop", "D1")))
        self.assertFalse(check("older", state, flags, ("stop", "D1")))
        self.assertFalse(check(woods.HARBOR_MAKU_SHA256, state, {}, ("credits", None)))
        self.assertFalse(check(woods.HARBOR_MAKU_SHA256, state | {"crystals": 2}, flags, ("credits", None)))
        self.assertFalse(check(woods.HARBOR_MAKU_SHA256, state, flags, ("stop", "D2")))

    def test_recorded_motion_can_resume_in_the_middle_of_a_hold(self):
        state = {"x": 914, "y": 2696}
        lane = {}
        unexpected_walk = lambda *args: self.fail("Should still be following the qualified leg")
        first = woods.follow(state, lane, woods.SHRINK, "stump", unexpected_walk, 12)
        second = woods.follow({"x": 913, "y": 2684}, lane, woods.SHRINK, "stump", unexpected_walk, 24)
        self.assertEqual((first["hold_frames"], first["release_frames"]), (12, 0))
        self.assertEqual((second["hold_frames"], second["release_frames"]), (16, 2))
        self.assertEqual(lane["index"], 1)

    def test_observer_reports_form_and_maze_transitions_only_where_meaningful(self):
        changes = observed_changes(capture(form=0), capture(combo=1))
        self.assertIn({"event": "form_changed", "previous": 0, "current": 5}, changes)
        self.assertIn({"event": "woods_combo_changed", "previous": 0, "current": 1}, changes)
        self.assertNotIn("woods_combo_changed", [event["event"] for event in
                         observed_changes(capture(0x12), capture(0x12, combo=3))])
        older = capture()
        older["observer"]["flags"].pop("woods_combo")
        self.assertNotIn("woods_combo_changed", [event["event"] for event in observed_changes(older, capture(combo=2))])
