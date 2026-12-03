import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
from campaign_progression import capture_d4_observer, read_d4_pot_item
import d4_route_regression as d4


CONTROL_DIR = Path(__file__).resolve().parent / "progression/d4_controls"
ROM = "a" * 64


def surface_report(rom_sha256=ROM, provenance="natural"):
    """Synthetic paired-runner shape for a settled A interaction at the pot."""
    before = dict(frame=100, module=7, indoors=1, submodule=0, room_id=0x38, lx=91, ly=281,
                  facing=2, link_state=4, layer=1, room_flags=0,
                  d4=dict(flippers=1, glove=0, hookshot=0, mask_owned=0, current_form=0, diving=0,
                          carrying=0, protector=0, small_keys=0, pot_attr=0x73, key_at_pot=False))
    after = copy.deepcopy(before)
    after["frame"] += 30
    op = {"kind": "tap", "button": "A", "frames": 30, "before": before, "after": after}
    target = {"rom_sha256": rom_sha256, "d4_pot_item": 8, "initial": before, "final": after,
              "route": {"schema": "oos.replay_route.v1", "start_provenance": provenance,
                        "end_provenance": provenance, "operations": [op], "selected_file": 1,
                        "seed": {"rom_sha256": rom_sha256, "bookmark_sha256": "b"*64,
                                 "sram_sha256": "c"*64, "file": 1, "provenance": provenance}}}
    return {"schema": "oos.paired_replay.v1", "mode": "dungeon", "targets": [target]}


def step(target, buttons, *, frames=10, observation=None, **state):
    before = target["final"]
    end = copy.deepcopy(before)
    end.update(state, frame=before["frame"] + frames)
    end["d4"].update(observation or {})
    target["route"]["operations"].append(dict(kind="hold", button=buttons, frames=frames, before=before, after=end))
    target["final"] = end
    return end


def start_route(report, **state):
    target = report["targets"][0]
    target["route"]["operations"].clear()
    target["initial"].update(state)
    target["final"] = target["initial"]
    return target


def dry_pickup_report(rom_sha256=ROM):
    report = surface_report(rom_sha256)
    t = start_route(report, room_id=0x12a, lx=470, ly=120, layer=0, link_state=0)
    step(t, "Right", room_id=56, lx=25)
    step(t, "Down", lx=88, ly=264)
    step(t, "A", observation=dict(carrying=1, pot_attr=0, key_at_pot=True))
    step(t, "Down", ly=288, observation=dict(carrying=0, small_keys=1, key_at_pot=False))
    return report


class D4RouteTests(unittest.TestCase):
    def status(self, check, report, rom=ROM):
        return d4.evaluate(check, rom, report)["status"]

    def test_three_recorded_controls(self):
        for name, check, rom, expected in (
            ("layout-a-v1", "pre_mask_w0", next(iter(d4.DRY_CONTROLS.values())), "failed"),
            ("layout-a-v2", "pre_mask_w0", list(d4.DRY_CONTROLS.values())[1], "failed"),
            ("baseline-surface", "pre_mask_surface", "8f95fdce17d25688fa6c2407c1991c5423b7d131f20cade7cdc2d439e1b1fd22", "passed"),
        ):
            receipt = json.loads((CONTROL_DIR/(name+".json")).read_text())
            with self.subTest(name=name):
                self.assertEqual(self.status(check, receipt, rom), expected)
                self.assertEqual(self.status("zero_key_rescue", receipt, rom), "unverified")
                self.assertEqual(self.status(check, receipt, ROM), "unverified")
                self.assertEqual(self.status(check, {**receipt, "tampered": True}, rom), "unverified")

    def test_surface_rejects_wrong_item_missed_contact_and_spent_room(self):
        for key, value in (("facing", 0), ("lx", 0), ("room_flags", 64), ("submodule", 1)):
            report = surface_report()
            report["targets"][0]["initial"][key] = value
            self.assertEqual(self.status("pre_mask_surface", report), "unverified", key)
        report = surface_report()
        self.assertEqual(self.status("pre_mask_surface", report), "passed")
        report["targets"][0]["d4_pot_item"] = 11
        self.assertEqual(self.status("pre_mask_surface", report), "unverified")

    def test_assistance_discontinuity_and_unsupported_seed(self):
        for update in ("fixture", "warp", "unknown"):
            self.assertEqual(self.status("pre_mask_surface", surface_report(ROM, update)), "unverified")
        for kind in ("restore", "write", "warp"):
            report = surface_report()
            report["targets"][0]["route"]["operations"].append({"kind": kind})
            self.assertEqual(self.status("pre_mask_surface", report), "unverified")
        report = surface_report()
        report["targets"][0]["route"]["operations"][0]["frames"] = 1
        self.assertEqual(self.status("pre_mask_surface", report), "unverified")
        report = surface_report()
        report["targets"][0]["route"]["seed"]["sram_sha256"] = None
        self.assertEqual(self.status("pre_mask_surface", report), "unverified")

    def test_dry_pickup_after_actual_w0_entry(self):
        report = dry_pickup_report()
        t = report["targets"][0]
        self.assertEqual(self.status("pre_mask_w0", report), "failed")
        t["initial"]["room_id"] = 0x37
        self.assertEqual(self.status("pre_mask_w0", report), "unverified")

    def test_unattributed_later_gain_and_known_counterexample_override(self):
        report = surface_report()
        target = report["targets"][0]
        step(target, "A", observation=dict(small_keys=1))
        self.assertEqual(self.status("pre_mask_surface", report), "unverified")
        known = list(d4.DRY_CONTROLS.values())[0]
        report = surface_report(known)
        t = start_route(report, room_id=0x12a, lx=470, ly=120)
        step(t, "Right", room_id=56, lx=25)
        step(t, "Down", lx=88, ly=264)
        step(t, "A", frames=30)
        self.assertEqual(self.status("pre_mask_w0", report, known), "failed")

    def test_post_mask_diving_lift_and_collection(self):
        report = surface_report()
        t = start_route(report, lx=80, ly=192)
        t["initial"]["d4"].update(mask_owned=1, current_form=2, protector=1, small_keys=3)
        step(t, "Y", layer=0, link_state=0, observation=dict(diving=1))
        step(t, "Down", lx=88, ly=264)
        step(t, "A", observation=dict(carrying=1, pot_attr=0, key_at_pot=True))
        step(t, "Down", ly=288, observation=dict(carrying=0, key_at_pot=False, small_keys=4))
        self.assertEqual(self.status("earned_mask_dive", report), "passed")
        t["route"]["operations"][2]["after"]["d4"]["key_at_pot"] = False
        self.assertEqual(self.status("earned_mask_dive", report), "unverified")

    def test_zero_key_warden_route(self):
        report = surface_report()
        t = start_route(report, room_id=0x28)
        step(t, "Up", frames=1, room_id=0x26)
        step(t, "Up", frames=1, room_id=0x46, observation=dict(warden_present=True, protector_healing=False))
        step(t, "B", room_flags=0x80, observation=dict(warden_present=False))
        step(t, "Y", observation=dict(protector_healing=True))
        step(t, "Y", observation=dict(mask_owned=1, protector=1), room_flags=0x80)
        self.assertEqual(self.status("zero_key_rescue", report), "passed")
        t["route"]["operations"][1]["after"]["d4"]["warden_present"] = False
        self.assertEqual(self.status("zero_key_rescue", report), "unverified")
        t["route"]["operations"][1]["after"]["d4"]["warden_present"] = True
        t["route"]["operations"][0]["after"]["d4"]["small_keys"] = 1
        self.assertEqual(self.status("zero_key_rescue", report), "unverified")
        self.assertEqual(self.status("zero_key_rescue", surface_report()), "unverified")

    def test_independent_post_warden_pot(self):
        report = surface_report()
        target = start_route(report, room_id=0x46, lx=360, ly=408, layer=0, link_state=0, room_flags=0x80)
        target["d4_warden_pot_item"] = 8
        target["initial"]["d4"].update(mask_owned=1, protector=1, warden_present=False, pot_tile=[45, 54])
        step(target, "A", observation=dict(carrying=1, pot_attr=0, key_at_pot=True))
        step(target, "Down", ly=432, observation=dict(carrying=0, small_keys=1, key_at_pot=False))
        self.assertEqual(self.status("post_warden_pot", report), "passed")
        self.assertEqual(self.status("zero_key_rescue", report), "unverified")
        for field, value in (("warden_present", True), ("mask_owned", 0), ("protector", 0),
                             ("pot_tile", [11, 36]), ("small_keys", 1)):
            changed = copy.deepcopy(report)
            changed["targets"][0]["initial"]["d4"][field] = value
            self.assertEqual(self.status("post_warden_pot", changed), "unverified", field)
        for field, value in (("room_flags", 0), ("lx", 88), ("layer", 1)):
            changed = copy.deepcopy(report)
            changed["targets"][0]["initial"][field] = value
            self.assertEqual(self.status("post_warden_pot", changed), "unverified", field)
        target["d4_warden_pot_item"] = 11
        self.assertEqual(self.status("post_warden_pot", report), "unverified")

    def test_earned_restore_needs_the_producer_receipt(self):
        report = surface_report()
        target = report["targets"][0]
        seed = target["route"]["seed"]
        seed.update(state_sha256="e"*64, sram_sha256=None)
        provenance = {k: seed[k] for k in ("state_sha256", "bookmark_sha256", "rom_sha256", "provenance")}
        target["route"]["operations"].insert(0, dict(kind="restore", after=target["initial"], **provenance))
        self.assertEqual(self.status("pre_mask_surface", report), "unverified")
        seed["parent_receipt_sha256"] = "d"*64
        self.assertEqual(self.status("pre_mask_surface", report), "passed")

    def test_observer_and_room_item_readback(self):
        memory = {0x7e00a0: 56, 0x7ef36f: 3, 0x7e0aab: 1, 0x7ef347: 1, 0x7e02b2: 2}
        self.assertEqual(capture_d4_observer(lambda a: memory.get(a, 0))["small_keys"], 3)
        rom = bytearray(0x18000)
        rom[0xe6c1:0xe6c5] = bytes.fromhex("bf 69 db 01")
        rom[0xe6c7:0xe6ca] = bytes.fromhex("a9 02 00")
        rom[0xdbd9:0xdbdb] = bytes.fromhex("00 80")
        rom[0x10000:0x10008] = bytes.fromhex("16 32 01 16 12 08 ff ff")
        self.assertEqual(read_d4_pot_item(rom), 8)
        self.assertIsNone(read_d4_pot_item(b""))
        rom[0xdbf5:0xdbf7] = bytes.fromhex("10 80")
        rom[0x10010:0x10015] = bytes.fromhex("5a 1b 08 ff ff")
        self.assertEqual(read_d4_pot_item(rom, room=0x46), 8)
        self.assertIsNone(read_d4_pot_item(rom, room=0x47))


if __name__ == "__main__":
    unittest.main()
