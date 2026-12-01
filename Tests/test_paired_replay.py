"""Offline unit tests for Scripts/QA/paired_replay.py.

Covers scenario validation (overworld + dungeon), WRAM assertion & predicate
evaluation, and 2-row comparison strip composition without requiring live Mesen.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
QA_DIR = REPO_ROOT / "Scripts" / "QA"
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import paired_replay as pr  # noqa: E402
import stop_saves as ss  # noqa: E402


def _make_frame(path: Path, color: tuple[int, int, int], size: tuple[int, int] = (256, 224)) -> Path:
    img = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(img)
    draw.rectangle((20, 20, size[0] - 20, size[1] - 20), outline=(255, 255, 255), width=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")
    return path


class PairedReplayTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_validate_overworld_scenario(self) -> None:
        raw = {
            "schema": "oos.paired_replay_scenario.v1",
            "title": "Courage shrine sealed west flank",
            "mode": "overworld",
            "setup": {
                "writes": [{"addr": "0x7EF4C6", "value": "0xDF", "op": "and"}],
                "warp": {"kind": "special_overworld", "parent": "$A6", "area": "$A6", "size": 1, "x": "0x0F40", "y": "0x08AB"},
                "extra_probes": {"courage_flag": {"addr": "0x7EF4C6", "mask": "0x20"}},
                "provenance": "warp",
            },
            "input_steps": [
                {"kind": "hold", "button": "Up", "frames": 76, "stop_when": {"field": "y", "op": "le", "value": "0x087D"}, "label": "north"},
                {"kind": "hold", "button": "Right", "frames": 42, "label": "toward_stairs"},
                {"kind": "hold", "button": "Up", "frames": 64, "label": "final_push"},
            ],
            "wram_assertions": [
                {"name": "still_overworld", "field": "module", "op": "eq", "value": 9},
                {"name": "flag_clear", "addr": "0x7EF4C6", "mask": "0x20", "op": "eq", "value": 0},
            ],
            "pass_predicate": {
                "all": [
                    {"all_assertions_pass": True},
                    {"not": {"all": [{"field": "module", "op": "eq", "value": 7}, {"field": "room_id", "op": "eq", "value": "$53"}]}},
                ]
            },
        }
        norm = pr.validate_scenario(raw)
        self.assertEqual(norm["mode"], "overworld")
        self.assertEqual(norm["setup"]["warp"]["area"], 0xA6)
        self.assertEqual(norm["setup"]["warp"]["x"], 0x0F40)
        self.assertEqual(norm["setup"]["writes"][0]["addr"], 0x7EF4C6)
        self.assertEqual(len(norm["input_steps"]), 3)
        self.assertEqual(len(norm["wram_assertions"]), 2)

        # CLI --validate-only accepts the scenario file
        sc_path = self.tmp / "courage_flank.json"
        sc_path.write_text(json.dumps(raw), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = pr.main(["--scenario", str(sc_path), "--validate-only"])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out.getvalue())["ok"])

    def test_validate_dungeon_scenario_chute_water_minecart(self) -> None:
        raw = {
            "title": "D6 Goron Mines cart ride and D5 chute/water check",
            "mode": "dungeon",
            "setup": {
                "warp": {
                    "kind": "dungeon_entrance",
                    "entrance": "$27",
                    "room_id": "$098",
                    "floor": 0,
                    "plane": 0,
                    "lx": 256,
                    "ly": 320,
                    "water_state": "0x00",
                    "minecart_track": 0,
                    "minecart_room": "$098",
                },
                "extra_probes": {"switch_ram_0": {"addr": "0x7E0230"}},
            },
            "input_steps": [
                {"kind": "hold", "button": "Up", "frames": 40, "label": "board_cart"},
                {"kind": "check_minecart", "track": 0, "expect_mounted": True, "expect_cart_present": True, "label": "riding"},
                {"kind": "warp", "warp": {"kind": "chute_drop", "prev_room_id": "$0DB", "room_id": "$0AC", "floor": -1, "plane": 0}, "label": "chute_land"},
                {"kind": "check_chute", "expect_room": "$0AC", "expect_floor": -1, "expect_plane": 0},
                {"kind": "check_water", "expect_water_state": 0, "mask": "0x01"},
                {"kind": "check_wram", "check": {"field": "room_flags", "op": "bit_clear", "value": "0x80"}},
            ],
            "wram_assertions": [
                {"field": "room_id", "op": "eq", "value": "$0AC"},
                {"field": "floor", "op": "eq", "value": -1},
                {"field": "layer", "op": "eq", "value": 0},
            ],
        }
        norm = pr.validate_scenario(raw)
        self.assertEqual(norm["mode"], "dungeon")
        self.assertEqual(norm["setup"]["warp"]["room_id"], 0x98)
        self.assertEqual(norm["setup"]["warp"]["entrance"], 0x27)
        self.assertEqual(norm["input_steps"][2]["warp"]["kind"], "chute_drop")
        self.assertEqual(norm["input_steps"][2]["warp"]["prev_room_id"], 0xDB)
        self.assertEqual(norm["input_steps"][2]["warp"]["room_id"], 0xAC)

    def test_walked_entrance_and_camera_regression(self):
        scenario = {
            "mode": "dungeon", "title": "Red Rock on foot",
            "setup": {"from_file_select": True},
            "input_steps": [{"kind": "walk_dungeon_entrance", "room": "$98", "entrance": "$27"},
                            {"kind": "check_dungeon_camera", "room": "$89"}],
        }
        steps = pr.validate_scenario(scenario)["input_steps"]
        self.assertEqual((steps[0]["entrance"], steps[0]["button"]), (0x27, "Up"))
        scenario["setup"]["writes"] = [{"addr": "0x7E0020", "value": 0}]
        with self.assertRaises(pr.ScenarioValidationError):
            pr.validate_scenario(scenario)

        scenario["input_steps"].append({"kind": "write", **scenario["setup"].pop("writes")[0]})
        with self.assertRaisesRegex(pr.ScenarioValidationError, "controller input throughout"):
            pr.validate_scenario(scenario)

        bridge = Mock()
        memory = {0x10: 7, 0x1B: 1, 0xA0: 0x89, 0x010E: 0x27,
                  0x20: 0x1530, 0xE8: 0x1202, 0x22: 0, 0xE2: 0xFFFE}
        def read(addr):
            return memory.get(addr & 0xFFFF, 0)
        bridge.read_memory.side_effect = read
        bridge.read_memory16.side_effect = read
        sample = pr.dungeon_camera_sample(bridge)
        self.assertEqual((sample["screen_x"], sample["screen_y"]), (2, 814))
        self.assertFalse(pr._camera_settled_in(sample, 0x89))
        with self.assertRaisesRegex(ValueError, "must start outside"):
            pr.walk_dungeon_entrance(bridge, 0x27, 0x98, "Up", 2)
        memory.update({0x10: 9, 0x1B: 0, 0xE8: 0x1500})
        def enter(*args):
            memory.update({0x10: 7, 0x1B: 1, 0xA0: 0x98, 0x010E: 0x28})
        with patch.object(pr, "_step_frames", side_effect=enter):
            with self.assertRaisesRegex(RuntimeError, "Wrong entrance"):
                pr.walk_dungeon_entrance(bridge, 0x27, 0x98, "Up", 2)
        self.assertTrue(pr._camera_settled_in(pr.dungeon_camera_sample(bridge), 0x98))

    def test_validate_scenario_rejects_mode_mismatches_and_bad_inputs(self) -> None:
        bad_cases = [
            # Dungeon warp in overworld mode
            {
                "title": "Bad mode",
                "mode": "overworld",
                "setup": {"warp": {"kind": "dungeon_entrance", "entrance": 1, "room_id": 0x98}},
                "input_steps": [{"kind": "hold", "button": "Up", "frames": 10}],
            },
            # Overworld warp in dungeon mode
            {
                "title": "Bad dungeon warp",
                "mode": "dungeon",
                "setup": {"warp": {"kind": "special_overworld", "area": 0xA6}},
                "input_steps": [{"kind": "hold", "button": "Up", "frames": 10}],
            },
            # check_minecart in overworld mode
            {
                "title": "Minecart in OW",
                "mode": "overworld",
                "setup": {"warp": {"kind": "overworld", "area": 0x00}},
                "input_steps": [{"kind": "check_minecart", "expect_mounted": True}],
            },
            # Unknown button name
            {
                "title": "Bad button",
                "mode": "overworld",
                "setup": {"warp": {"kind": "overworld", "area": 0x00}},
                "input_steps": [{"kind": "hold", "button": "Turbo", "frames": 10}],
            },
            # Empty steps
            {
                "title": "No steps",
                "mode": "dungeon",
                "setup": {"warp": {"kind": "dungeon_room", "room_id": 0x97}},
                "input_steps": [],
            },
            # Invalid plane (must be 0 or 1)
            {
                "title": "Bad plane",
                "mode": "dungeon",
                "setup": {"warp": {"kind": "dungeon_room", "room_id": 0x97, "plane": 2}},
                "input_steps": [{"kind": "hold", "button": "Up", "frames": 4}],
            },
        ]
        for idx, case in enumerate(bad_cases):
            with self.subTest(case=idx):
                with self.assertRaises(pr.ScenarioValidationError):
                    pr.validate_scenario(case)

    def test_predicate_and_assertion_evaluation_overworld_and_dungeon(self) -> None:
        # Overworld bypass failure (like Courage Island Alt A entering room $53 with flag clear)
        ow_assertions = [
            pr._validate_atomic_check({"name": "stayed_outside", "field": "module", "op": "eq", "value": 9}, field="a0"),
            pr._validate_atomic_check({"name": "moved_north", "field": "y", "delta_from": "initial", "op": "lt", "value": -10}, field="a1"),
            pr._validate_atomic_check({"name": "flag_clear", "addr": "0x7EF4C6", "mask": "0x20", "op": "eq", "value": 0}, field="a2"),
        ]
        ow_pred = pr._validate_predicate(
            {
                "all": [
                    {"all_assertions_pass": True},
                    {"not": {"field": "room_id", "op": "eq", "value": 0x53}},
                ]
            },
            field="pred",
        )

        landed_ctx = {
            "initial": {"module": 9, "area": 0xA6, "room_id": 0x151, "link_x": 0x0F40, "link_y": 0x08AB, "wram": {"0x7EF4C6": 0x00}},
            "final": {"module": 9, "area": 0xA6, "room_id": 0x151, "link_x": 0x0F48, "link_y": 0x087D, "wram": {"0x7EF4C6": 0x00}},
            "phases": {},
        }
        landed_ctx["assertions"] = pr.evaluate_assertions(ow_assertions, landed_ctx)
        landed_ok, _ = pr.evaluate_predicate(ow_pred, landed_ctx)
        self.assertTrue(landed_ok)

        bypass_ctx = {
            "initial": {"module": 9, "area": 0xA6, "room_id": 0x151, "link_x": 0x0F40, "link_y": 0x08AB, "wram": {"0x7EF4C6": 0x00}},
            "final": {"module": 7, "area": 0xA6, "room_id": 0x53, "link_x": 0x0678, "link_y": 0x0BC0, "wram": {"0x7EF4C6": 0x00}},
            "phases": {},
        }
        bypass_ctx["assertions"] = pr.evaluate_assertions(ow_assertions, bypass_ctx)
        bypass_ok, bypass_trace = pr.evaluate_predicate(ow_pred, bypass_ctx)
        self.assertFalse(bypass_ok)
        self.assertFalse(bypass_trace["passed"])

        # Dungeon chute + minecart + water + bitmask assertions
        dg_assertions = [
            pr._validate_atomic_check({"field": "room_id", "op": "in", "value": [0x97, 0x98]}, field="d0"),
            pr._validate_atomic_check({"field": "minecart.track_room", "op": "eq", "value": 0x97}, field="d1"),
            pr._validate_atomic_check({"field": "minecart.cart_count", "op": "between", "value": [1, 1]}, field="d2"),
            pr._validate_atomic_check({"field": "water_state", "op": "bit_set", "value": 0x02}, field="d3"),
            pr._validate_atomic_check({"field": "plane", "op": "eq", "value": 0}, field="d4"),
        ]
        dg_ctx = {
            "initial": {"room_id": 0x98, "layer": 0, "water_state": 0x00},
            "final": {
                "room_id": 0x97,
                "layer": 0,
                "water_state": 0x03,
                "minecart": {"track_room": 0x97, "cart_count": 1, "mounted": False},
            },
            "phases": {},
        }
        dg_ctx["assertions"] = pr.evaluate_assertions(dg_assertions, dg_ctx)
        dg_ok, _ = pr.evaluate_predicate(None, dg_ctx)
        self.assertTrue(dg_ok, dg_ctx["assertions"])

        # Duplicate $A3 cart (cart_count == 2) fails between [1, 1]
        dg_ctx["final"]["minecart"]["cart_count"] = 2
        dg_ctx["assertions"] = pr.evaluate_assertions(dg_assertions, dg_ctx)
        dg_dup_ok, _ = pr.evaluate_predicate(None, dg_ctx)
        self.assertFalse(dg_dup_ok)

    def test_compose_comparison_strip_layout_and_pixel_output(self) -> None:
        s0 = _make_frame(self.tmp / "landed-start.png", (30, 60, 120))
        e0 = _make_frame(self.tmp / "landed-end.png", (40, 140, 80))
        s1 = _make_frame(self.tmp / "alt-a-start.png", (30, 60, 120))
        e1 = _make_frame(self.tmp / "alt-a-end.png", (160, 40, 40))
        s2 = _make_frame(self.tmp / "alt-b-start.png", (30, 60, 120), size=(128, 112))  # resized cleanly
        e2 = _make_frame(self.tmp / "alt-b-end.png", (160, 40, 40), size=(128, 112))

        out_png = self.tmp / "out" / "paired_comparison.png"
        info = pr.compose_comparison_strip(
            [
                {
                    "label": "Landed",
                    "rom_sha256": "10c131f3deadbeef",
                    "start_png": s0,
                    "end_png": e0,
                    "passed": True,
                    "start_subtitle": "area=$A6 (0F40,08AB)",
                    "end_subtitle": "area=$A6 blocked outside",
                },
                {
                    "label": "Alt A",
                    "rom_sha256": "964a9da0deadbeef",
                    "start_png": s1,
                    "end_png": e1,
                    "passed": False,
                    "start_subtitle": "area=$A6 (0F40,08AB)",
                    "end_subtitle": "rm=$053 BYPASS flag=0",
                },
                {
                    "label": "Alt B",
                    "rom_sha256": "d9506e14deadbeef",
                    "start_png": s2,
                    "end_png": e2,
                    "passed": False,
                    "start_subtitle": "area=$A6 (0F40,08AB)",
                    "end_subtitle": "rm=$053 BYPASS flag=0",
                },
            ],
            out_png,
            title="Courage shrine west flank",
            mode="overworld",
        )

        self.assertTrue(out_png.is_file())
        self.assertEqual(info["columns"], 3)
        with Image.open(out_png) as img:
            self.assertEqual(img.size, (info["width"], info["height"]))
            # 3 columns of 256px + 4*10px padding = 808px wide
            self.assertEqual(img.width, 10 + 3 * (256 + 10))
            # Top banner (34) + pad(10) + 2*(hdr 34 + frame 224) + row_gap(12) + pad(10) = 582px tall
            self.assertEqual(img.height, 34 + 10 + 2 * (34 + 224) + 12 + 10)
            # Verify green PASS header on col 0 outcome vs red FAIL header on col 1 outcome
            row_bot_hdr_y = 34 + 10 + 34 + 224 + 12 + 2
            col0_hdr_px = img.getpixel((10 + 2, row_bot_hdr_y))
            col1_hdr_px = img.getpixel((10 + 256 + 10 + 2, row_bot_hdr_y))
            self.assertGreater(col0_hdr_px[1], col0_hdr_px[0])  # green > red for PASS
            self.assertGreater(col1_hdr_px[0], col1_hdr_px[1])  # red > green for FAIL

    def test_parse_candidate_spec(self) -> None:
        label, path = pr.parse_candidate_spec("alt_a=/tmp/foo.sfc")
        self.assertEqual(label, "alt_a")
        self.assertEqual(path.name, "foo.sfc")
        with self.assertRaises(ValueError):
            pr.parse_candidate_spec("missing_equals.sfc")
        with self.assertRaises(ValueError):
            pr.parse_candidate_spec("=no_label.sfc")

    def test_resolve_and_audit_seed_stop_and_bookmark(self) -> None:
        beats = [
            "B01_INTRO", "B02_D1", "B03_POST_D1", "B04_D2", "B05_D3", "B06_HARBOR_S1",
            "B07_D4", "B08_MID_EXPLORE", "B09_S2_D6", "B10_D7", "B11_GARRISON_S3",
            "B12_SKY_D8", "B13_FORTRESS_FINALE",
        ]
        tracker = {
            "beats": [{"id": b} for b in beats],
            "entries": [
                {"id": "sword", "name": "Sword", "beat": "B01_INTRO", "kind": "required", "sram": "$7EF359=1", "location": "Intro"},
                {"id": "hookshot", "name": "Hookshot", "beat": "B04_D2", "kind": "required", "sram": "$7EF342", "location": "D2"},
                {"id": "song_healing", "name": "Healing", "beat": "B03_POST_D1", "kind": "song", "sram": "$7EF3B1 $01", "location": "Post D1"},
            ],
            "flags": [
                {"id": "maku", "name": "Maku", "sram": "$7EF3D6 $02", "beat": "B01_INTRO"},
            ],
            "early_allowed": [],
        }
        atlas_path = self.tmp / "atlas.json"
        atlas_path.write_text(json.dumps({"tracker": tracker}), encoding="utf-8")

        def make_srm(path: Path, sets: dict[int, int]) -> Path:
            blk = bytearray(0x500)
            for addr, val in sets.items():
                blk[addr - ss.BASE] = val
            blk[0x4FE:0x500] = ((0x5A5A - ss.srm.word_sum(blk)) & 0xFFFF).to_bytes(2, "little")
            img = bytearray(ss.srm.SRM_SIZE)
            img[0:0x500] = blk
            path.write_bytes(bytes(img))
            return path

        good_srm = make_srm(
            self.tmp / "d1.srm",
            {0x7EF359: 1, 0x7EF3D6: 2, 0x7EF3C5: 2, 0x7EF36C: 24},
        )
        bad_srm = make_srm(
            self.tmp / "d1_overfull.srm",
            {0x7EF359: 1, 0x7EF342: 1, 0x7EF3D6: 2, 0x7EF3C5: 2, 0x7EF36C: 24},
        )
        landed_rom = self.tmp / "landed.sfc"
        landed_rom.write_bytes(b"LANDED-TEST-ROM")
        rom_sha = hashlib.sha256(b"LANDED-TEST-ROM").hexdigest()

        scenario = pr.validate_scenario({
            "title": "D1 stop audit test",
            "mode": "dungeon",
            "stop": "D1",
            "srm_seed": str(good_srm),
            "setup": {"warp": {"kind": "dungeon_room", "room_id": "$04A"}},
            "input_steps": [{"kind": "hold", "button": "Up", "frames": 8}],
        })

        # 1. Valid D1 seed passes save_audit
        resolved, report = pr.resolve_and_audit_seed(
            scenario=scenario, landed_rom=landed_rom, audit_atlas=atlas_path
        )
        self.assertEqual(resolved, good_srm.resolve())
        self.assertIsNotNone(report)
        self.assertTrue(report["ok"])
        self.assertEqual(report["stop"], "D1")

        # 2. Invalid D1 seed (has D2 hookshot) fails fast with ValueError
        with self.assertRaisesRegex(ValueError, "save_audit"):
            pr.resolve_and_audit_seed(
                scenario=scenario,
                landed_rom=landed_rom,
                cli_srm_seed=bad_srm,
                audit_atlas=atlas_path,
            )

        # 3. Matching stop-bookmark resolves SRM and stop; mismatched ROM hash raises
        bm = self.tmp / "stop_d1.bookmark.json"
        bm.write_text(
            json.dumps({
                "schema": "oracle.playtest-bookmark.v1",
                "rom": {"sha256": rom_sha},
                "cartridge_sram": {
                    "path": str(good_srm),
                    "sha256": hashlib.sha256(good_srm.read_bytes()).hexdigest(),
                },
                "audit": {"stop": "D1", "ok": True},
            }),
            encoding="utf-8",
        )
        bm_scenario = pr.validate_scenario({
            "title": "D1 bookmark audit test",
            "mode": "dungeon",
            "setup": {"warp": {"kind": "dungeon_room", "room_id": "$04A"}},
            "input_steps": [{"kind": "hold", "button": "Up", "frames": 8}],
        })
        bm_seed, bm_report = pr.resolve_and_audit_seed(
            scenario=bm_scenario,
            landed_rom=landed_rom,
            cli_stop_bookmark=bm,
            audit_atlas=atlas_path,
        )
        self.assertEqual(bm_seed, good_srm.resolve())
        self.assertEqual(bm_report["stop"], "D1")

        other_rom = self.tmp / "other.sfc"
        other_rom.write_bytes(b"DIFFERENT-ROM")
        with self.assertRaisesRegex(ValueError, "job ROM"):
            pr.resolve_and_audit_seed(
                scenario=bm_scenario,
                landed_rom=other_rom,
                cli_stop_bookmark=bm,
                audit_atlas=atlas_path,
            )


if __name__ == "__main__":
    unittest.main()
