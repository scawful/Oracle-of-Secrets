#!/usr/bin/env python3
"""Unit tests for Scripts/QA/prewalk.py, Data/routes/*.json, and impact_router T0 wiring."""
from __future__ import annotations

import json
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
