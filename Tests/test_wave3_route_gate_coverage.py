#!/usr/bin/env python3
"""Offline unit tests for Wave 3 route_gate lag coverage, tape formats, and drift math.

Uses synthetic fixtures and checked-in route_gate baselines only (no ROM, no emulator,
no external scratch or AFS paths required).
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))

import route_gate as rg  # noqa: E402

BASELINE_DIR = ROOT / "Tests" / "baselines" / "route_gate"
REGISTRY = BASELINE_DIR / "routes.json"
BLANK_8K_SRAM_SHA256 = "9f1dcbc35c350d6027f98be0f5c8b43b42ca52b7604459c0c42be3aa88913d47"

# Ground-truth Wave 3 region partitions (correcting lag_census.py FORT/EXP_* mislabels).
D3_DARKNUT_ROOMS = frozenset({"room:057", "room:058", "room:070", "room:071", "room:072", "room:081", "room:082"})
SHRINE_OF_POWER_DARKNUT_ROOMS = frozenset({"room:073", "room:075", "room:076", "room:083", "room:084", "room:085", "room:086"})
FORTRESS_D9_DARKNUT_ROOMS = frozenset({"room:00C", "room:03D", "room:06D"})
SCAWFUL_ONLY_FORTRESS_ROOM_IDS = frozenset({0x7B, 0x7C, 0x7D, 0x8B, 0x8C, 0x8D, 0x9B, 0x9C, 0x9D})
SCAWFUL_ONLY_FORTRESS_ROOMS = frozenset(f"room:{rid:03X}" for rid in SCAWFUL_ONLY_FORTRESS_ROOM_IDS)
SCAWFUL_ONLY_FORTRESS_AREA_IDS = frozenset({0x4B, 0x4C, 0x53, 0x54, 0x9C})
ROOT_NEXUS_PUFFSTOOL_ROOMS = frozenset({"room:136", "room:137", "room:139", "room:13A"})
D5_GLACIA_WAVE3_ROOMS = frozenset({"room:09F", "room:0AC", "room:0AE", "room:0CF", "room:0DD"})


def _record(frames: list[tuple[str, int]]) -> dict[str, object]:
    """Build a compressed route_gate lag record from synthetic (location_key, is_lag) frames."""
    rec = rg.LagRecorder()
    nmi = 0
    for idx, (key, is_lag) in enumerate(frames):
        if not is_lag:
            nmi = (nmi + 1) & 0xFF
        rec.record(idx, key, nmi)
    return {"frames": rec.frames, "sequence": rec.sequence, "lag_runs": rec.lag_runs}


def _select_first_missing(
    targets: list[dict[str, object]],
    baselined: set[str],
    unregistered_earned: set[str],
) -> dict[str, object] | None:
    """Return the highest-priority non-scawful-only Wave 3 target with zero earned tapes."""
    for entry in targets:
        if entry.get("scawful_only"):
            continue
        loc = str(entry["location"])
        if loc not in baselined and loc not in unregistered_earned:
            return entry
    return None


class TestCommittedWave3BaselineCoverage(unittest.TestCase):
    def _load_three_baselines(self) -> tuple[dict[str, dict], set[str]]:
        docs: dict[str, dict] = {}
        covered: set[str] = set()
        for name in ("lag_d2_tail_palace.json", "lag_d3_kalyxo_ferry.json", "lag_d6_clear.json"):
            path = BASELINE_DIR / name
            self.assertTrue(path.is_file(), f"missing committed baseline {path}")
            doc = json.loads(path.read_text())
            self.assertEqual(doc.get("schema"), rg.BASELINE_SCHEMA, name)
            docs[name] = doc
            covered.update(doc.get("rooms", {}).keys())
        return docs, covered

    def test_existing_baselines_cover_d3_darknuts_d6_minecarts_and_wayward(self) -> None:
        _docs, covered = self._load_three_baselines()
        expected_covered = {
            "area:23",
            "area:2E",
            "area:2F",
            "area:36",
            "area:3D",
            "room:057",
            "room:058",
            "room:070",
            "room:071",
            "room:072",
            "room:081",
            "room:082",
            "room:098",
            "room:0D7",
            "room:0D8",
            "room:0D9",
            "room:0DA",
        }
        self.assertTrue(expected_covered <= covered, sorted(expected_covered - covered))

    def test_existing_three_baselines_miss_unbaselined_wave3_hotspots(self) -> None:
        _docs, covered = self._load_three_baselines()
        unbaselined = {
            "area:A8",
            "room:0F7",
            "room:129",
            "room:13F",
            "room:09F",
            "room:0DD",
            "room:0AC",
            "room:0AE",
            "room:0CF",
            "room:139",
            "room:13A",
            "room:137",
            "room:00A",
            "room:00B",
            "room:04A",
            "room:02B",
            "room:03B",
            "room:00C",
            "room:03D",
            "room:06D",
            "room:084",
            "room:088",
            "room:092",
        }
        self.assertEqual(covered & unbaselined, set())

    def test_checked_in_routes_exclude_scawful_only_fortress_space(self) -> None:
        _defaults, routes = rg.load_registry(REGISTRY)
        self.assertTrue(routes)
        for route in routes:
            for cp in route.checkpoints:
                room_spec = cp.expect.get("room")
                if room_spec and "eq" in room_spec:
                    self.assertNotIn(room_spec["eq"], SCAWFUL_ONLY_FORTRESS_ROOM_IDS, f"{route.id}:{cp.name}")
                area_spec = cp.expect.get("area")
                if area_spec and "eq" in area_spec:
                    self.assertNotIn(area_spec["eq"], SCAWFUL_ONLY_FORTRESS_AREA_IDS, f"{route.id}:{cp.name}")


class TestControllerTapeV1Compatibility(unittest.TestCase):
    def test_route_gate_loads_oos_controller_tape_v1_entries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            tape_path = tmp / "earned.tape.json"
            tape_doc = {
                "schema": "oos.controller-tape.v1",
                "total_frames": 150,
                "entries": [["", 60], ["START", 5], ["RIGHT", 85]],
            }
            tape_path.write_text(json.dumps(tape_doc))
            tape_sha = hashlib.sha256(tape_path.read_bytes()).hexdigest()

            blank_sram = tmp / "blank_8k.srm"
            blank_sram.write_bytes(bytes(8192))
            blank_sha = hashlib.sha256(blank_sram.read_bytes()).hexdigest()
            self.assertEqual(blank_sha, BLANK_8K_SRAM_SHA256)

            reg_path = tmp / "routes.json"
            reg_doc = {
                "schema": rg.REGISTRY_SCHEMA,
                "defaults": {"tolerance": 120},
                "routes": [
                    {
                        "id": "synthetic_wave3_sky",
                        "title": "Synthetic Wave 3 oos.controller-tape.v1 route",
                        "optional": True,
                        "expected_runtime_s": 10,
                        "tape": {
                            "path": str(tape_path),
                            "key": "entries",
                            "order": "button_frames",
                            "frames": 150,
                            "sha256": tape_sha,
                        },
                        "seed_sram": {
                            "path": str(blank_sram),
                            "sha256": blank_sha,
                        },
                        "checkpoints": [
                            {"name": "tower_1f", "frame": 120, "expect": {"indoors": 1, "room": "0x0F7"}},
                            {"name": "title_end", "frame": 150, "expect": {"module": 0}},
                        ],
                        "resume_points": [],
                    }
                ],
            }
            reg_path.write_text(json.dumps(reg_doc))

            _defaults, routes = rg.load_registry(reg_path)
            (route,) = routes
            self.assertTrue(route.optional)
            self.assertEqual(route.frames, 150)
            self.assertEqual(route.seed_sha256, BLANK_8K_SRAM_SHA256)
            self.assertEqual(route.checkpoints[0].expect["room"], {"eq": 0x0F7})
            self.assertEqual(rg.load_tape(route), [("", 60), ("START", 5), ("RIGHT", 85)])

    def test_route_gate_rejects_unwrapped_raw_list_tape(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            raw_tape = tmp / "raw-list.json"
            raw_tape.write_text(json.dumps([["", 60], ["UP", 40]]))
            route = rg.Route(
                id="raw_list_fixture",
                title="raw_list_fixture",
                tape_path=raw_tape,
                tape_key="entries",
                tape_order="button_frames",
                tape_sha256=hashlib.sha256(raw_tape.read_bytes()).hexdigest(),
                frames=100,
                seed_path=tmp / "seed.srm",
                seed_sha256=None,
                checkpoints=[],
            )
            with self.assertRaises(TypeError):
                rg.load_tape(route)

    def test_optional_route_allows_earned_rom_sha_without_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            reg_path = tmp / "routes.json"
            rom_sha = "541ceb0d7b4fbaa309af35d056fc221a1e45e48cf8554ed1f681a2ee5ae5b2cd"
            reg_doc = {
                "schema": rg.REGISTRY_SCHEMA,
                "routes": [
                    {
                        "id": "tower_d8_92_fixture",
                        "optional": True,
                        "earned_rom": {"sha256": rom_sha},
                        "tape": {"path": str(tmp / "t.json"), "key": "entries", "frames": 100},
                        "seed_sram": {"path": str(tmp / "blank_8k.srm"), "sha256": BLANK_8K_SRAM_SHA256},
                        "checkpoints": [{"name": "d8_92", "frame": 80, "expect": {"indoors": 1, "room": "0x092"}}],
                    }
                ],
            }
            reg_path.write_text(json.dumps(reg_doc))
            _defaults, (route,) = rg.load_registry(reg_path)
            self.assertIsNone(route.earned_rom)
            self.assertEqual(route.earned_rom_sha256, rom_sha)
            self.assertTrue(route.optional)


class TestWave3LagClassificationAndDrift(unittest.TestCase):
    def test_wave3_lag_improvements_pass_without_regression(self) -> None:
        def build(counts: dict[str, int]) -> dict[str, object]:
            frames: list[tuple[str, int]] = [("boot", 0)] * 60
            for loc in ("area:A8", "room:0F7", "room:09F", "room:0DD", "room:139"):
                lag = counts[loc]
                frames += [(loc, 1)] * lag + [(loc, 0)] * (120 - lag)
            return _record(frames)

        before = build({"area:A8": 37, "room:0F7": 29, "room:09F": 39, "room:0DD": 34, "room:139": 53})
        after = build({"area:A8": 10, "room:0F7": 0, "room:09F": 2, "room:0DD": 8, "room:139": 4})
        cmp = rg.compare_lag(before, after)
        self.assertIsNone(cmp["divergence"])
        self.assertEqual(cmp["regressions"], [])
        self.assertEqual(cmp["total_lag"]["baseline"], 192)
        self.assertEqual(cmp["total_lag"]["current"], 24)

    def test_wave3_lag_regression_in_poltergeist_room_fails(self) -> None:
        base = _record([("boot", 0)] * 60 + [("room:09F", 1)] * 2 + [("room:09F", 0)] * 118)
        regressed = _record([("boot", 0)] * 60 + [("room:09F", 1)] * 24 + [("room:09F", 0)] * 96)
        cmp = rg.compare_lag(base, regressed)
        self.assertIsNone(cmp["divergence"])
        self.assertEqual([r["location"] for r in cmp["regressions"]], ["room:09F"])
        self.assertIn("lag_frames", cmp["regressions"][0]["failed_metrics"])
        self.assertEqual(cmp["regressions"][0]["deltas"]["lag_frames"], 22)

    def test_v1_fastrom_lag_cut_triggers_divergence_cutoff(self) -> None:
        # Cutting 160 lag frames in room:057 moves the room:0F7 transition earlier by 160 frames
        # (> DEFAULT_DIVERGENCE_FRAMES = 120), moving room:0F7 into post_divergence_locations.
        base = _record(
            [("boot", 0)] * 60
            + [("room:057", 1)] * 180
            + [("room:057", 0)] * 120
            + [("room:0F7", 0)] * 120
        )
        faster = _record(
            [("boot", 0)] * 60
            + [("room:057", 1)] * 20
            + [("room:057", 0)] * 120
            + [("room:0F7", 0)] * 280
        )
        cmp = rg.compare_lag(base, faster)
        self.assertIsNotNone(cmp["divergence"])
        self.assertEqual(cmp["divergence"]["index"], 2)
        self.assertEqual(cmp["divergence"]["frame"], 200)
        self.assertEqual(cmp["post_divergence_locations"], ["room:0F7"])
        self.assertEqual(cmp["regressions"], [])

    def test_wave3_ground_truth_region_partitions_and_first_missing(self) -> None:
        groups = [
            D3_DARKNUT_ROOMS,
            SHRINE_OF_POWER_DARKNUT_ROOMS,
            FORTRESS_D9_DARKNUT_ROOMS,
            SCAWFUL_ONLY_FORTRESS_ROOMS,
            ROOT_NEXUS_PUFFSTOOL_ROOMS,
            D5_GLACIA_WAVE3_ROOMS,
        ]
        for i, left in enumerate(groups):
            for right in groups[i + 1 :]:
                self.assertEqual(left & right, set())

        commit_4e1abb2be_targets = [
            {"location": "area:23", "scawful_only": False},
            {"location": "room:0F7", "scawful_only": False},
            {"location": "area:A8", "scawful_only": False},
            {"location": "room:02D", "scawful_only": False},
        ]
        first_4e = _select_first_missing(
            commit_4e1abb2be_targets,
            baselined={"area:23"},
            unregistered_earned={"room:0F7"},
        )
        self.assertEqual(first_4e["location"], "area:A8")

        commit_fd9c781c9_targets = [
            {"location": "room:057", "scawful_only": False},
            {"location": "room:07C", "scawful_only": True},
            {"location": "room:04A", "scawful_only": False},
            {"location": "room:09F", "scawful_only": False},
            {"location": "room:139", "scawful_only": False},
            {"location": "room:00C", "scawful_only": False},
        ]
        first_fd = _select_first_missing(
            commit_fd9c781c9_targets,
            baselined={"room:057"},
            unregistered_earned={"room:04A"},
        )
        self.assertEqual(first_fd["location"], "room:09F")


if __name__ == "__main__":
    unittest.main()
