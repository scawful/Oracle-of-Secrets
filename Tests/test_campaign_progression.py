"""Exercise source-derived objective suggestions and capture-only metrics."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))
import campaign_progression as progress


def capture(frame=0, *, module=9, sub=0, room=0, area=0x33, game=2, crystals=0, x=0, y=0,
            health=24, flags=None, inventory=None):
    state = {"module": module, "sub": sub, "bright_q": 15, "indoors": int(module == 7),
             "game_state": game, "crystals": crystals, "room": room, "area": area,
             "saved_world": 0, "x": x, "y": y}
    return {"frame": frame, "state": state,
            "observer": {"schema": progress.OBSERVER_SCHEMA, "health": health,
                         "flags": flags or {}, "inventory": inventory or {}}}


class ProgressionTests(unittest.TestCase):
    def test_first_maku_meeting_and_heart_capacity_have_separate_evidence(self):
        before = capture(flags={"maku_tree": 0}, health=4)
        after = capture(flags={"maku_tree": 1}, health=4)
        before["observer"]["max_health"] = after["observer"]["max_health"] = 24
        self.assertEqual(progress.observed_changes(before, after), [{"event": "maku_first_meeting"}])
        received = capture(flags={"maku_tree": 1}, health=32)
        received["observer"]["max_health"] = 32
        self.assertEqual(progress.observed_changes(after, received),
                         [{"event": "max_health_changed", "previous": 24, "current": 32}])
        del before["observer"]["max_health"]
        self.assertEqual(progress.observed_changes(before, after), [{"event": "maku_first_meeting"}])

    def test_observer_is_read_only_and_distinguishes_paired_items(self):
        class Runtime:
            def u8(self, address):
                return {0x7EF344: 2, 0x7EF353: 1, 0x7EF34C: 3, 0x7EF3AD: 255}.get(address, 0)

            def u16(self, address):
                return 0

        result = progress.capture_observer(Runtime())
        self.assertEqual(result["inventory"], {"magic_powder": 2, "ocarina": 3})
        self.assertEqual(result["health"], 0)

    def test_stage_and_parallel_frontier_never_infer_item_ownership(self):
        result = progress.suggest(capture(crystals=0x52, flags={"story": 0x02}))
        self.assertEqual(result["stage"], "D4_D5_D6")
        self.assertEqual([item["id"][:2] for item in result["unlocks"]], ["D4", "D5", "D6"])
        self.assertEqual(result["inventory"], {})
        self.assertTrue(all(item["kind"] == "marker_candidate" for item in result["unlocks"]))

    def test_d7_reveal_requires_six_essences_and_d8_award_is_not_peacetime(self):
        result = progress.suggest(capture(crystals=0x77))
        self.assertEqual(result["stage"], "D7")
        result = progress.suggest(capture(game=3, crystals=0xFF))
        self.assertEqual(result["stage"], "Post_D8")
        self.assertEqual(result["objectives"][0]["id"], "maku_seed")
        self.assertIn("cleared file", result["warnings"][-1])
        result = progress.suggest(capture(game=3, crystals=0xFF, flags={"maku_tree": 2}))
        self.assertEqual(result["unlocks"][0]["kind"], "gate_condition_met")

    def test_legacy_capture_and_ending_boundaries(self):
        legacy = capture(game=0)
        del legacy["observer"]
        result = progress.suggest(legacy)
        self.assertEqual(result["stage"], "Part0_Intro")
        self.assertTrue(any("sidecar absent" in warning for warning in result["warnings"]))
        self.assertEqual(progress.suggest(capture(module=0x19))["stage"], "ending")
        self.assertEqual(progress.suggest(capture(module=0x1A, sub=0x20))["stage"], "credits")
        self.assertEqual(progress.suggest(capture(module=0x1A, sub=0x26))["stage"], "credits_end")

    def test_follower_and_loot_compare_only_shared_fields_and_keep_capture_bounds(self):
        initial = capture(flags={"follower": 1, "part00": 1}, inventory={"lamp": 1})
        initial["observer"]["supplies"] = {"rupees": 8, "bombs": 3}
        cutscene = capture(120, module=14, flags={"follower": 1, "part00": 1}, inventory={"lamp": 1})
        cutscene["observer"]["supplies"] = {"rupees": 8, "bombs": 3}
        tail = capture(430, area=0x23, flags={"follower": 0, "part00": 3},
                       inventory={"lamp": 1, "hammer": 1})
        tail["observer"]["supplies"] = {"rupees": 12, "bombs": 2, "arrows": 16}
        result = progress.episode_metrics({"initial": initial, "steps": [{"after": cutscene}, {"after": tail}]})
        self.assertEqual((result["location_changes"], result["follower_changes"],
                          result["part00_changes"], result["loot_observations"]), (1, 1, 1, 1))
        events = {entry["event"]: entry for entry in result["events"]}
        self.assertEqual(events["part00_bits_set"]["mask"], 2)
        self.assertEqual(events["inventory_slots_set"]["items"], ["hammer"])
        self.assertEqual(events["supply_balances_increased"]["gains"], {"rupees": 4})
        self.assertEqual(events["follower_changed"]["before"]["frame"], 120)
        self.assertEqual(events["follower_changed"]["capture"]["frame"], 430)

    def test_metrics_use_measured_pairs_and_never_count_inherited_prizes(self):
        initial = capture(crystals=2)
        samples = [
            capture(10, x=3, y=4, crystals=2, health=20, inventory={"ocarina": 1}),
            capture(20, area=0x3B, crystals=0x12, health=21),
            capture(30, module=0x12, crystals=0x12),
            capture(40, module=0x12, crystals=0x12),
            capture(50, module=0x1A, sub=0x20, crystals=0x12),
            capture(60, module=0x1A, sub=0x26, crystals=0x12),
        ]
        result = progress.episode_metrics({"initial": initial, "steps": [{"after": s} for s in samples]})
        self.assertEqual((result["position_delta"], result["location_changes"]), (7, 1))
        self.assertEqual((result["hp_lost"], result["hp_recovered"]), (4, 1))
        self.assertEqual(result["game_over_entries"], 1)
        self.assertEqual([(event["event"], event.get("mask")) for event in result["events"]], [
            ("inventory_slots_set", None), ("crystal_bits_set", 0x10), ("game_over", None),
            ("credits_entered", None), ("credits_terminal", None),
        ])


if __name__ == "__main__":
    unittest.main()
