"""Focused contracts for bounded, read-only campaign encounter skills."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))
from campaign_encounter import available_chests, check_small_key_seam, choose_action


class Runtime:
    """Expose only the read operations available to the policy."""

    def __init__(self):
        self.state = {"x": 500, "y": 500, "module": 7, "sub": 0, "indoors": 1,
                      "area": 0, "room": 0xAB, "bright_q": 15, "msg_sub": 0}
        self.ram = {0x7E002F: 6, 0x7EF36D: 24, 0x7EF359: 1}
        self.sprites = []

    def probe(self):
        return self.state

    def u8(self, addr):
        return self.ram.get(addr, 0)

    def u16(self, addr):
        return self.ram.get(addr, 0)

    def list_active_sprites(self):
        return self.sprites


def actor(id_, *, slot=0, x=520, y=500, state=9, subtype=0):
    return {"slot": slot, "type": id_, "state": state, "subtype": subtype, "x": x, "y": y}


class EncounterTests(unittest.TestCase):
    def setUp(self):
        self.runtime = Runtime()
        self.memory = {}

    def decide(self, goal):
        return choose_action(self.runtime, goal, self.memory, remaining_frames=160)

    def test_combat_filters_npc_projectile_and_unverified_subtype(self):
        self.runtime.sprites = [actor(0x76), actor(0x46), actor(0x11, subtype=2)]
        result = self.decide({"kind": "combat"})
        self.assertEqual(result["evidence"]["reason"], "no_supported_target_in_range")

    def test_combat_faces_attacks_and_requires_same_sprite_defeat(self):
        goal = {"kind": "combat", "sprite": [0x6D, 0]}
        rat = actor(0x6D, slot=2)
        self.runtime.sprites = [rat]
        self.runtime.ram.update({0x7E002F: 0, 0x7E0E52: 2})
        self.assertEqual(self.decide(goal)["action"], "right")
        self.runtime.ram[0x7E002F] = 6
        self.assertEqual(self.decide(goal)["action"], "b")
        rat["state"] = 0x0A  # Carried, not defeated.
        self.runtime.ram[0x7E0E52] = 0
        self.assertEqual(self.decide(goal)["status"], "running")
        rat["state"] = 6
        self.assertEqual(self.decide(goal)["evidence"]["reason"], "same_sprite_defeat_state_observed")

    def test_damage_triggers_retreat_and_selected_tool_checks(self):
        goal = {"kind": "combat", "weapon": "fire_rod"}
        self.runtime.sprites = [actor(0x6E)]
        self.assertEqual(self.decide(goal)["evidence"]["reason"], "requested_y_tool_not_selected")
        self.runtime.ram.update({0x7EF345: 1, 0x7E0202: 9, 0x7E0303: 5, 0x7EF36E: 8})
        self.assertEqual(self.decide(goal)["action"], "y")
        self.runtime.ram[0x7EF36D] = 20
        result = self.decide(goal)
        self.assertEqual(result["action"], "left")
        self.assertEqual(result["evidence"]["reason"], "retreat_after_damage")

    def test_npc_dialogue_checks_expected_message_after_contact(self):
        goal = {"kind": "interact", "target": "npc", "sprite": [0x76, 0],
                "scope": {"indoors": 1, "room": 0xAB}, "message": 0x1C}
        self.runtime.sprites = [actor(0x76, x=514)]
        self.assertEqual(self.decide(goal)["action"], "a")
        self.runtime.state["module"] = 0x0E
        self.runtime.ram.update({0x7E1CD8: 1, 0x7E1CF0: 0x1C})
        self.assertEqual(self.decide(goal)["evidence"]["reason"], "npc_dialogue_opened")

    def test_chest_requires_live_slot_and_the_matching_flag(self):
        goal = {"kind": "interact", "target": "chest", "chest_entry": 0x184A,
                "scope": {"indoors": 1, "room": 0xAB}, "x": 500, "y": 500}
        self.runtime.ram.update({0x7E002F: 0, 0x7E06E2: 0x184A, 0x7E0402: 0x0100})
        self.assertEqual(self.decide(goal)["action"], "a")
        self.runtime.ram[0x7E0402] |= 0x0200
        self.assertEqual(self.decide(goal)["evidence"]["reason"], "chest_flag_set_after_input")

    def house_chest_fixture(self):
        runtime = self.runtime
        runtime.state.update(room=0x104, x=2424, y=8664)
        runtime.ram.update({0x7E0496: 2, 0x7E0498: 2, 0x7E06E0: 0x184A})
        for offset in (0, 1, 64, 65):
            runtime.ram[0x7F2000 + 0x184A // 2 + offset] = 0x58
        return runtime

    def test_discovers_the_verified_house_chest_south_approach(self):
        runtime = self.house_chest_fixture()
        self.assertEqual(available_chests(runtime, runtime.state), [{
            "kind": "interact", "target": "chest", "scope": {"indoors": 1, "room": 0x104},
            "x": 2344, "y": 8584, "face": "up", "chest_entry": 0x184A,
        }])
        runtime.ram[0x7E0402] = 0x0100
        self.assertEqual(available_chests(runtime, runtime.state), [])

    def test_chest_approach_crosses_contact_line_before_pressing_a(self):
        runtime = self.house_chest_fixture()
        runtime.state.update(x=2344, y=8586)
        runtime.ram[0x7E002F] = 0
        goal, = available_chests(runtime, runtime.state)
        self.assertEqual(self.decide(goal)["evidence"]["reason"], "approach_chest_contact_line")
        runtime.state["y"] = 8584
        self.assertEqual(self.decide(goal)["action"], "a")

    def test_chest_discovery_refuses_ambiguous_or_unverified_geometry(self):
        for mutation in ({0x7E00EE: 1}, {0x7E0496: 3}, {0x7E0496: 4, 0x7E06E2: 0x184A},
                         {0x7E06E0: 0x384A}, {0x7E06E0: 0x984A},
                         {0x7F2000 + 0x184A // 2 + 65: 0},
                         {0x7F2000 + 0x184A // 2 + 128: 0x58}):
            with self.subTest(mutation=mutation):
                runtime = self.house_chest_fixture()
                with patch.dict(runtime.ram, mutation):
                    self.assertEqual(available_chests(runtime, runtime.state), [])
        self.runtime.state["sub"] = 1
        self.assertEqual(available_chests(self.runtime, self.runtime.state), [])

    def test_equip_requires_post_menu_dispatch_confirmation(self):
        goal = {"kind": "equip", "tool": "fire_rod"}
        self.runtime.ram[0x7EF345] = 1
        self.assertEqual(self.decide(goal)["action"], "start")
        self.runtime.state["module"] = 0x0E
        self.runtime.ram.update({0x7E0200: 4, 0x7E0202: 2})
        self.assertEqual(self.decide(goal)["action"], "down")
        self.runtime.ram[0x7E0202] = 9
        self.assertEqual(self.decide(goal)["evidence"]["reason"], "close_items_to_verify")
        self.runtime.ram[0x7E0200] = 8
        self.assertEqual(self.decide(goal)["action"], "neutral")
        self.runtime.state["module"] = 7
        self.runtime.ram.update({0x7E0200: 0, 0x7E0303: 5})
        self.assertEqual(self.decide(goal)["evidence"]["reason"], "target_verified_after_close")

    def test_reciprocal_small_key_seam_fixture(self):
        # Structural fields from b68 z3ed dungeon-describe-room $05F / $04F.
        source = {"status": "success", "room_id": 0x05F, "doors": [
            {"index": 0, "direction": "North", "position": 2, "type_id": "0x1C"}]}
        dest = {"status": "success", "room_id": 0x04F, "doors": [
            {"index": 0, "direction": "South", "position": 8, "type_id": "0x1C"}]}
        self.assertEqual(check_small_key_seam(source, dest, 0, 0)["status"], "blocked_if_closed")
        allowed = check_small_key_seam(source, dest, 0, 1)
        self.assertEqual(allowed["status"], "key_available")
        self.assertFalse(allowed["geometry_verified"])
        dest["doors"][0]["position"] = 7
        self.assertEqual(check_small_key_seam(source, dest, 0, 1)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
