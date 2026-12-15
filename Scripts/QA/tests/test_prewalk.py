#!/usr/bin/env python3
"""Unit tests for Scripts/QA/prewalk.py, Data/routes/*.json, and impact_router T0 wiring."""
from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "QA"))
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Build"))

import impact_router  # noqa: E402
import prewalk  # noqa: E402


def _make_audit(rooms: list[dict], findings: list[dict] | None = None, inter: list[dict] | None = None) -> dict:
    return {
        "Dungeon Path Audit": {
            "rooms": rooms,
            "findings": findings or [],
            "inter_room_pairs": inter or [],
        }
    }


def _make_room(room_hex: str, pairs: list[tuple[str, str, str]], findings: list[dict] | None = None) -> dict:
    rid = int(room_hex, 16)
    return {
        "room_id": rid,
        "room_id_hex": room_hex,
        "portal_pairs": [
            {
                "from_room_id": rid,
                "from_room_id_hex": room_hex,
                "to_room_id": rid,
                "to_room_id_hex": room_hex,
                "from_portal_id": a,
                "to_portal_id": b,
                "min_capability": cap,
            }
            for a, b, cap in pairs
        ],
        "findings": findings or [],
    }


@unittest.skipUnless(os.environ.get("OOS_ACT1_INSPECT_PROJECT"), "requires the retained Act I authoring bundle")
class TestOracleFootTile(unittest.TestCase):
    def test_saved_key_block_and_big_chest(self):
        project = Path(os.environ["OOS_ACT1_INSPECT_PROJECT"])
        for room, x, y, object_id, handler in (
                ("3B", "6", "24", "0xF98", "small key"),
                ("7F", "30", "29", "0xFB1", "$01EC19")):
            with self.subTest(room=room), redirect_stdout(StringIO()) as output:
                self.assertEqual(prewalk.main(["--inspect", room, x, y, "--rom", str(project.with_name("rom")),
                                               "--project-context", str(project), "--format", "json",
                                               "--z3ed", str(Path.home() / ".local/bin/z3ed")]), 0)
                report = json.loads(output.getvalue())
                self.assertIn(object_id, [obj["id"] for obj in report["object_bounds_at_tile"]])
                self.assertIn(handler, " ".join(report["oracle_source_handlers"]))
                self.assertEqual(report["collision"]["COLMAPA $7F2000"], "58")
                self.assertEqual([c["item_id"] for c in report["room_chests"]], [] if room == "3B" else ["0x21"])


class TestPrewalkHelpers(unittest.TestCase):
    def test_normalize_hex(self) -> None:
        self.assertEqual(prewalk.normalize_hex("bf"), "0xBF")
        self.assertEqual(prewalk.normalize_hex("0xce"), "0xCE")
        self.assertEqual(prewalk.normalize_hex("$10"), "0x10")
        self.assertEqual(prewalk.normalize_hex(0x09), "0x09")

    def test_is_capability_worse(self) -> None:
        self.assertTrue(prewalk.is_capability_worse("foot", "feather"))
        self.assertTrue(prewalk.is_capability_worse("foot", "cart"))
        self.assertTrue(prewalk.is_capability_worse("foot", "unreachable"))
        self.assertTrue(prewalk.is_capability_worse("feather", "unreachable"))
        self.assertTrue(prewalk.is_capability_worse("cart", "unreachable"))
        self.assertFalse(prewalk.is_capability_worse("foot", "foot"))
        self.assertFalse(prewalk.is_capability_worse("feather", "foot"))
        self.assertFalse(prewalk.is_capability_worse("unreachable", "foot"))
        self.assertFalse(prewalk.is_capability_worse("unreachable", "feather"))

    def test_extract_z3ed_json_strips_info_logs(self) -> None:
        raw = (
            "[11:41:04.524] [INFO ] [General] Expanded tile32 flag: 190\n"
            '{"changed_maps": ["0x10"]}\n'
        )
        self.assertEqual(prewalk.extract_z3ed_json(raw), {"changed_maps": ["0x10"]})


class TestRouteEvaluation(unittest.TestCase):
    def setUp(self) -> None:
        self.route = {
            "schema_version": 1,
            "dungeon": "D5",
            "name": "Glacia Estate",
            "rooms": ["0xBF", "0xCE", "0xCD"],
            "default_capabilities": ["foot"],
            "legs": [
                {
                    "id": "bf_corridor",
                    "room": "0xBF",
                    "from": "0xBF:door_W",
                    "to": "0xBF:door_S",
                    "capabilities": ["foot"],
                },
                {
                    "id": "ce_chest",
                    "room": "0xCE",
                    "from": "0xCE:chest_0",
                    "to": "0xCE:door_N",
                    "capabilities": ["foot"],
                },
                {
                    "id": "cd_predicted",
                    "room": "0xCD",
                    "from": "0xCD:door_E",
                    "to": "0xCD:stair_0",
                    "capabilities": ["foot"],
                    "advisory": True,
                },
            ],
        }

    def test_pass_including_reversed_pair_lookup(self) -> None:
        doc = _make_audit(
            [
                _make_room("0xBF", [("0xBF:door_W", "0xBF:door_S", "foot")]),
                # Reversed order relative to route leg:
                _make_room("0xCE", [("0xCE:door_N", "0xCE:chest_0", "foot")]),
                _make_room("0xCD", [("0xCD:door_E", "0xCD:stair_0", "unreachable")]),
            ],
            findings=[
                {
                    "code": "unreachable_portal",
                    "room_id_hex": "0xCD",
                    "from_portal_id": "0xCD:stair_0",
                    "message": "isolated stair",
                }
            ],
        )
        res = prewalk.evaluate_route(self.route, doc)
        self.assertTrue(res["passed"])
        self.assertEqual(len(res["failures"]), 0)
        self.assertEqual(len(res["advisories"]), 1)
        self.assertEqual(len(res["unreachable_portals"]), 1)
        self.assertEqual(res["unreachable_portals"][0]["portal_id"], "0xCD:stair_0")

        strict = prewalk.evaluate_route(self.route, doc, strict_findings=True)
        self.assertFalse(strict["passed"])

    def test_fails_when_feather_needed_but_only_foot_held(self) -> None:
        doc = _make_audit(
            [
                _make_room("0xBF", [("0xBF:door_W", "0xBF:door_S", "feather")]),
                _make_room("0xCE", [("0xCE:door_N", "0xCE:chest_0", "foot")]),
                _make_room("0xCD", [("0xCD:door_E", "0xCD:stair_0", "foot")]),
            ]
        )
        res = prewalk.evaluate_route(self.route, doc)
        self.assertFalse(res["passed"])
        self.assertEqual(len(res["failures"]), 1)
        self.assertEqual(res["failures"][0]["id"], "bf_corridor")
        self.assertEqual(res["failures"][0]["status"], "insufficient_capability")

    def test_fails_when_unreachable_or_missing(self) -> None:
        doc = _make_audit(
            [
                _make_room("0xBF", []),
                _make_room("0xCE", [("0xCE:door_N", "0xCE:chest_0", "unreachable")]),
            ]
        )
        res = prewalk.evaluate_route(self.route, doc, allow_partial=True)
        self.assertFalse(res["passed"])
        statuses = {f["id"]: f["status"] for f in res["failures"]}
        self.assertEqual(statuses, {"bf_corridor": "missing_portal", "ce_chest": "unreachable"})


class TestLockedDoorGate(unittest.TestCase):
    """dungeon-path-audit treats locked doors as solid; intact vanilla 0x39 flags the same way."""

    @staticmethod
    def _finding(room_hex: str, pid: str) -> dict:
        return {"code": "unreachable_portal", "room_id_hex": room_hex, "from_portal_id": pid,
                "location": "", "message": "isolated"}

    def test_key_door_and_chest_behind_it_are_annotated(self) -> None:
        door = "0xB0:door_W_pos8_0x1C(34,47)"
        chest = "0xB0:chest_0(14,44)"
        room = _make_room("0xB0", [], [self._finding("0xB0", door), self._finding("0xB0", chest)])
        room["portals"] = [{"id": door, "kind": "door", "door_type": "0x1C"}, {"id": chest, "kind": "chest"}]
        got = {f["portal_id"]: f for f in prewalk.collect_unreachable_portal_findings(_make_audit([room]))}
        self.assertEqual(got[door]["gate"], "locked_door")
        self.assertEqual(got[chest]["gate"], "behind_locked_door?")
        self.assertEqual(got[chest]["locked_doors"], [door])

    def test_control_room_without_locked_door_has_no_gate(self) -> None:
        chest = "0xCE:chest_0(10,10)"
        room = _make_room("0xCE", [], [self._finding("0xCE", chest)])
        room["portals"] = [{"id": "0xCE:door_N_pos2_0x00(46,4)", "kind": "door", "door_type": "0x00"}, {"id": chest, "kind": "chest"}]
        got = prewalk.collect_unreachable_portal_findings(_make_audit([room]))
        self.assertNotIn("gate", got[0])


class TestDungeonDiff(unittest.TestCase):
    def test_detects_capability_regression_and_new_unreachable_portal(self) -> None:
        old_doc = _make_audit(
            [
                _make_room(
                    "0xBF",
                    [("0xBF:door_W", "0xBF:door_S", "foot")],
                ),
                _make_room(
                    "0xCE",
                    [("0xCE:door_N", "0xCE:chest_0", "foot")],
                ),
            ]
        )
        new_doc = _make_audit(
            [
                _make_room(
                    "0xBF",
                    [("0xBF:door_W", "0xBF:door_S", "feather")],
                ),
                _make_room(
                    "0xCE",
                    [("0xCE:door_N", "0xCE:chest_0", "unreachable")],
                ),
            ],
            findings=[
                {
                    "code": "unreachable_portal",
                    "room_id_hex": "0xCE",
                    "from_portal_id": "0xCE:chest_0",
                    "message": "isolated chest",
                }
            ],
        )
        diff = prewalk.diff_dungeon_audits(old_doc, new_doc)
        self.assertEqual(len(diff["regressions"]), 2)
        self.assertEqual(len(diff["new_unreachable_portals"]), 1)
        # Reversing direction yields improvements and zero regressions
        rev = prewalk.diff_dungeon_audits(new_doc, old_doc)
        self.assertEqual(len(rev["regressions"]), 0)
        self.assertEqual(len(rev["improvements"]), 2)


class TestOverworldDiff(unittest.TestCase):
    def _walk(self, comps: list[dict], items: list[dict]) -> dict:
        return {"map": "0x10", "components": comps, "items": items}

    def test_detects_lost_edge_split_unattached_and_shrink(self) -> None:
        old_w = self._walk(
            comps=[{"id": 12, "cells": 1474, "edges": ["S:23-23", "W:10-12"]}],
            items=[
                {"kind": "entrance", "name": "entrance:2", "target": "0x26", "components": ["12"], "component_cells": 1474},
                {"kind": "exit", "name": "exit:2", "target": "0x4A", "components": ["12"], "component_cells": 1474},
            ],
        )
        # Split + lost S edge + shrunk cells
        new_w = self._walk(
            comps=[
                {"id": 12, "cells": 1000, "edges": ["W:10-12"]},
                {"id": 24, "cells": 164, "edges": []},
            ],
            items=[
                {"kind": "entrance", "name": "entrance:2", "target": "0x26", "components": ["24"], "component_cells": 164},
                {"kind": "exit", "name": "exit:2", "target": "0x4A", "components": ["12"], "component_cells": 1000},
            ],
        )
        regs = prewalk.diff_overworld_walks(old_w, new_w, map_hex="0x10", mode_label="bushes")
        kinds = {r["kind"] for r in regs}
        self.assertIn("item_lost_edge", kinds)
        self.assertIn("item_component_split", kinds)
        self.assertIn("item_component_shrunk", kinds)
        self.assertIn("map_lost_edge", kinds)

    def test_detects_unattached_item(self) -> None:
        old_w = self._walk(
            comps=[{"id": 24, "cells": 165, "edges": []}],
            items=[{"kind": "entrance", "name": "entrance:2", "target": "0x26", "components": ["24"], "component_cells": 165}],
        )
        new_w = self._walk(
            comps=[{"id": 24, "cells": 164, "edges": []}],
            items=[{"kind": "entrance", "name": "entrance:2", "target": "0x26", "components": [], "component_cells": 0}],
        )
        regs = prewalk.diff_overworld_walks(old_w, new_w, map_hex="0x10")
        self.assertEqual([r["kind"] for r in regs], ["item_unattached"])

    def test_clean_when_component_grows(self) -> None:
        old_w = self._walk(
            comps=[{"id": 24, "cells": 164, "edges": ["S:23-23"]}],
            items=[{"kind": "entrance", "name": "entrance:2", "target": "0x26", "components": ["24"], "component_cells": 164}],
        )
        new_w = self._walk(
            comps=[{"id": 24, "cells": 165, "edges": ["S:23-23"]}],
            items=[{"kind": "entrance", "name": "entrance:2", "target": "0x26", "components": ["24"], "component_cells": 165}],
        )
        regs = prewalk.diff_overworld_walks(old_w, new_w, map_hex="0x10")
        self.assertEqual(regs, [])


class TestRouteSpecsAndRouterIntegration(unittest.TestCase):
    def test_all_route_specs_valid_schema(self) -> None:
        routes_dir = REPO_ROOT / "Data" / "routes"
        expected = {"d5_glacia.json", "d6_goron_mines.json", "d1_mushroom_grotto.json"}
        found = {p.name for p in routes_dir.glob("*.json")}
        self.assertTrue(expected.issubset(found), f"Missing route specs: {expected - found}")
        for name in sorted(expected):
            spec = prewalk.load_route_spec(routes_dir / name)
            self.assertEqual(spec["schema_version"], 1)
            self.assertGreater(len(spec["rooms"]), 0)
            self.assertGreater(len(spec["legs"]), 0)
            for leg in spec["legs"]:
                self.assertIn("from", leg)
                self.assertIn("to", leg)
                self.assertIn("id", leg)

    def test_impact_router_includes_prewalk_for_room_data(self) -> None:
        for path in (
            "Data/dungeons/custom_collision.json",
            "Data/room_state.json",
            "Data/routes/d5_glacia.json",
            "Data/Rooms/example.json",
        ):
            with self.subTest(path=path):
                plan = impact_router.route_paths([path], repo_root=REPO_ROOT)
                self.assertIn("Scripts/QA/prewalk.py", plan["t0_gates"])

    def test_cli_audit_json_roundtrip(self) -> None:
        import contextlib
        import io

        doc = _make_audit(
            [
                _make_room("0xBF", [("0xBF:door_W_pos2_0x00(2,47)", "0xBF:door_S_pos8_0x00(46,58)", "feather")]),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "audit.json"
            p.write_text(json.dumps(doc), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = prewalk.main([
                    "--route", str(REPO_ROOT / "Data" / "routes" / "d5_glacia.json"),
                    "--audit-json", str(p),
                    "--rooms", "0xBF",
                    "--format", "json",
                ])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["passed"])
            self.assertEqual(payload["failures"][0]["min_capability"], "feather")


class TestPrewalkFailsOnEmptyInput(unittest.TestCase):
    """Review 2026-12-02 HIGH 1/2: prewalk must not PASS when it checked nothing."""

    ROUTE = {
        "dungeon": "DX",
        "name": "test",
        "rooms": ["0xBF"],
        "legs": [{"id": "l0", "room": "0xBF", "from": "0xBF:a", "to": "0xBF:b"}],
    }

    def test_rooms_filter_dropping_every_leg_fails(self) -> None:
        doc = _make_audit([_make_room("0xBF", [("0xBF:a", "0xBF:b", "foot")])])
        res = prewalk.evaluate_route(self.ROUTE, doc, rooms_filter={"0x01"})
        self.assertEqual(res["legs_evaluated"], 0)
        self.assertFalse(res["passed"])

    def test_partial_with_empty_audit_fails_unless_skips_allowed(self) -> None:
        empty = _make_audit([])
        res = prewalk.evaluate_route(self.ROUTE, empty, allow_partial=True)
        self.assertEqual(res["legs_skipped"], 1)
        self.assertFalse(res["passed"])
        # Even with --allow-skips, 0 evaluated legs is still a failure.
        res = prewalk.evaluate_route(self.ROUTE, empty, allow_partial=True, allow_skips=True)
        self.assertFalse(res["passed"])

    def test_leg_less_vanilla_spec_fails_on_empty_audit(self) -> None:
        spec = {"dungeon": "EP", "name": "v", "rooms": ["0xC9"], "legs": []}
        self.assertFalse(prewalk.evaluate_route(spec, _make_audit([]), vanilla=True)["passed"])
        ok = _make_audit([_make_room("0xC9", [("0xC9:a", "0xC9:b", "foot")])])
        self.assertTrue(prewalk.evaluate_route(spec, ok, vanilla=True)["passed"])

    def test_cli_vanilla_dungeon_enforces_strict_findings(self) -> None:
        import contextlib
        import io

        bad_room = _make_room("0xC9", [("0xC9:a", "0xC9:b", "foot")])
        bad_room["findings"] = [
            {"code": "unreachable_portal", "room_id_hex": "0xC9", "from_portal_id": "0xC9:door_N", "message": "blocked"}
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "audit.json"
            p.write_text(json.dumps(_make_audit([bad_room])), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                rc = prewalk.main(["--vanilla", "--dungeon", "EP", "--audit-json", str(p)])
        self.assertEqual(rc, 1)

    def test_diff_with_empty_new_audit_reports_missing_rooms(self) -> None:
        old = _make_audit([_make_room("0xBF", [("0xBF:a", "0xBF:b", "foot")])])
        diff = prewalk.diff_dungeon_audits(old, _make_audit([]))
        self.assertEqual(diff["rooms_compared"], 0)
        self.assertEqual([r["kind"] for r in diff["regressions"]], ["room_missing"])

    def test_run_diff_fails_when_zero_rooms_compared(self) -> None:
        from unittest import mock

        with mock.patch.object(prewalk, "run_z3ed_json", return_value=_make_audit([])):
            res = prewalk.run_diff(Path("old.sfc"), Path("new.sfc"), skip_overworld=True)
        self.assertFalse(res["passed"])
        self.assertTrue(res["coverage_errors"])

    def test_verify_dag_builds_runnable_prewalk_command(self) -> None:
        import oos_verify_dag

        cmd, reason = oos_verify_dag._gate_command(
            "Scripts/QA/prewalk.py", REPO_ROOT, None, None, None, dry_run=False
        )
        self.assertIsNone(cmd)
        self.assertIn("requires --rom", reason)
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "x.sfc"
            rom.write_bytes(b"\0")
            cmd, reason = oos_verify_dag._gate_command(
                "Scripts/QA/prewalk.py", REPO_ROOT, rom, None, None, dry_run=False
            )
        self.assertIsNone(reason)
        self.assertEqual(cmd[2:], ["--route", "all", "--rom", str(rom)])


if __name__ == "__main__":
    unittest.main()


class TestEdgeRingWitness(unittest.TestCase):
    """z3ed walks the room's outer ring (rows/cols 0-1, 62-63); flag it, ignore door approaches."""

    def test_counts_ring_cells_away_from_endpoints(self) -> None:
        # Start at an S door approach (31,60), walk down to row 62, west along it, up col 1.
        path = [{"x": 31, "y": 60}, {"x": 31, "y": 61}, {"x": 31, "y": 62}]
        path += [{"x": x, "y": 62} for x in range(30, 0, -1)]
        path += [{"x": 1, "y": y} for y in range(61, 40, -1)]
        path += [{"x": 2, "y": 40}, {"x": 3, "y": 40}, {"x": 4, "y": 40}, {"x": 5, "y": 40}]
        steps = prewalk.edge_ring_steps(path)
        self.assertGreater(steps, 30)

    def test_door_approach_cells_are_not_counted(self) -> None:
        path = [{"x": 31, "y": 62}, {"x": 31, "y": 61}, {"x": 31, "y": 60}, {"x": 31, "y": 59}]
        path += [{"x": 31, "y": y} for y in range(58, 30, -1)]
        self.assertEqual(prewalk.edge_ring_steps(path), 0)
        self.assertEqual(prewalk.edge_ring_steps([]), 0)
        self.assertEqual(prewalk.edge_ring_steps(None), 0)

    def test_edge_ring_note_does_not_change_pass(self) -> None:
        ring = [{"x": 2, "y": 2}] + [{"x": x, "y": 0} for x in range(2, 40)] + [{"x": 40, "y": 10}]
        room = _make_room("0xBF", [("0xBF:a", "0xBF:b", "foot")])
        room["portal_pairs"][0]["witness_path"] = ring
        spec = {"dungeon": "DX", "name": "t", "rooms": ["0xBF"],
                "legs": [{"id": "l0", "room": "0xBF", "from": "0xBF:a", "to": "0xBF:b"}]}
        res = prewalk.evaluate_route(spec, _make_audit([room]))
        self.assertTrue(res["passed"])
        self.assertEqual([leg["id"] for leg in res["edge_ring_legs"]], ["l0"])
        self.assertIn("NOTE  [l0]", prewalk._format_route_text(res))

    def test_known_issue_is_printed_but_still_fails(self) -> None:
        spec = {"dungeon": "DX", "name": "t", "rooms": ["0xBF"],
                "legs": [{"id": "l0", "room": "0xBF", "from": "0xBF:a", "to": "0xBF:b",
                          "known_issue": "bug Z1"}]}
        res = prewalk.evaluate_route(spec, _make_audit([_make_room("0xBF", [("0xBF:a", "0xBF:b", "unreachable")])]))
        self.assertFalse(res["passed"])
        self.assertIn("[known: bug Z1]", prewalk._format_route_text(res))


class TestRouteSpecRegressions(unittest.TestCase):
    """Per-route regression against a trimmed z3ed audit of the current game.

    Fixtures: Scripts/QA/tests/fixtures/prewalk_<route>_d32de420.json = z3ed
    dungeon-path-audit on a master build of live project ROM d32de420, trimmed
    to the route's leg pairs. Regenerate when the route or the live rooms change
    (run prewalk on a private build, then re-trim). A leg may only fail when it
    names its bug in `known_issue`; advisory legs must name the mechanic z3ed
    cannot model and the walk evidence.
    """

    FIXTURES = REPO_ROOT / "Scripts" / "QA" / "tests" / "fixtures"
    # Expected gated failures on d32de420, each with a named cause (see known_issue).
    EXPECTED = {
        "d1_mushroom_grotto": {
            "passed": False,
            "failures": {"19_east_bomb_to_scroll_chest", "2a_south_to_east_key"},
            "advisories": {"4b_minish_arch_to_mushroom_chest", "1a_gust_launch_to_treasure_chest",
                           "6a_north_shutter_to_boss_door"},
        },
        "d5_glacia": {
            "passed": False,
            "failures": {"cc_entry_to_big_chest", "cd_nw_stair_to_ae", "cf_north_to_west", "bc_br_to_tr"},
            "advisories": {"cb_east_corridor_hookshot"},
        },
        "d6_goron_mines": {"passed": True, "failures": set(), "advisories": set()},
    }

    def _run(self, route: str) -> tuple[dict, dict]:
        spec = prewalk.load_route_spec(REPO_ROOT / "Data" / "routes" / f"{route}.json")
        doc = prewalk.load_audit_doc(self.FIXTURES / f"prewalk_{route}_d32de420.json")
        return spec, prewalk.evaluate_route(spec, doc)

    def _check(self, route: str) -> None:
        spec, res = self._run(route)
        exp = self.EXPECTED[route]
        self.assertEqual(res["legs_evaluated"], len(spec["legs"]))
        self.assertEqual(res["coverage_errors"], [])
        self.assertEqual(res["passed"], exp["passed"])
        self.assertEqual({leg["id"] for leg in res["failures"]}, exp["failures"])
        self.assertEqual({leg["id"] for leg in res["advisories"]}, exp["advisories"])
        # Every leg names a door/chest/stair that exists on the current ROM.
        self.assertFalse([leg["id"] for leg in res["legs"] if leg["status"] == "missing_portal"])
        for leg in res["failures"]:
            self.assertTrue(leg["known_issue"], f"{route}:{leg['id']} fails without a named bug")
        for leg in spec["legs"]:
            if leg.get("advisory"):
                self.assertTrue(leg.get("mechanic") and leg.get("evidence"),
                                f"{route}:{leg['id']} advisory needs mechanic + evidence")
            if leg.get("known_issue"):
                self.assertFalse(leg.get("advisory"), f"{route}:{leg['id']} known_issue legs stay gated")

    def test_d1_mushroom_grotto(self) -> None:
        self._check("d1_mushroom_grotto")
        spec, _ = self._run("d1_mushroom_grotto")
        # V4 cut rooms stay out; Option 1 East 7 is a normal door.
        self.assertFalse({"0x0A", "0x0B", "0x1B"} & set(spec["rooms"]))
        self.assertTrue(any("door_E_pos7_0x00(58,31)" in leg["to"] for leg in spec["legs"]))

    def test_d5_glacia(self) -> None:
        self._check("d5_glacia")
        _, res = self._run("d5_glacia")
        # F4 $BC chain TL -> BL -> BR -> TR -> $BD. BR -> TR crosses the closed N8
        # shutter mid-leg (z3ed gap Z4); on e9fa5dbb it passed only along the edge ring.
        bc = {leg["id"]: leg["status"] for leg in res["legs"] if leg["id"].startswith("bc_")}
        self.assertEqual(bc, {"bc_tl_west_to_bl": "pass", "bc_bl_to_br": "pass",
                              "bc_br_to_tr": "unreachable", "bc_tr_to_bd": "pass"})

    def test_d6_goron_mines(self) -> None:
        self._check("d6_goron_mines")
