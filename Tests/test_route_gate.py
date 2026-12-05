#!/usr/bin/env python3
"""Offline tests for Scripts/QA/route_gate.py (registry, checkpoints, lag math; no emulator)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))

import route_gate as rg  # noqa: E402

REGISTRY = ROOT / "Tests" / "baselines" / "route_gate" / "routes.json"


def route_doc(**overrides):
    doc = {
        "id": "fixture",
        "tape": {"path": "${AFS}/fixture/tape.json", "key": "inputs", "frames": 100},
        "seed_sram": {"path": "${AFS}/fixture/seed.srm"},
        "checkpoints": [
            {"name": "enter", "frame": 40, "tolerance": 5, "expect": {"room": "0x098", "indoors": 1}},
            {"name": "reward", "frame": 90, "expect": {"essences": {"mask": "0x01"}, "max_hp": {"min": 56}}},
        ],
        "final": {"slot": 1, "sram_expect": {"essences": "0x53"}},
    }
    doc.update(overrides)
    return doc


class RegistryTests(unittest.TestCase):
    def write(self, routes, **extra):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "routes.json"
        path.write_text(json.dumps({"schema": rg.REGISTRY_SCHEMA, "routes": routes, **extra}))
        return path

    def test_parses_routes_and_expands_afs(self):
        os.environ["ROUTE_GATE_AFS"] = "/afs-root"
        try:
            _, routes = rg.load_registry(self.write([route_doc()], defaults={"tolerance": 30}))
        finally:
            os.environ.pop("ROUTE_GATE_AFS")
        (route,) = routes
        self.assertEqual(route.tape_path, Path("/afs-root/fixture/tape.json"))
        self.assertEqual(route.checkpoints[0].expect["room"], {"eq": 0x98})
        self.assertEqual((route.checkpoints[0].lo, route.checkpoints[0].hi), (35, 45))
        self.assertEqual(route.checkpoints[1].tolerance, 30)  # registry default
        self.assertEqual(route.checkpoints[1].expect["essences"], {"mask": 1})
        self.assertEqual(route.final_slot, 1)

    def test_rejects_bad_registry(self):
        bad_field = route_doc(checkpoints=[{"name": "x", "frame": 5, "expect": {"nope": 1}}])
        bad_order = route_doc(checkpoints=[{"name": "a", "frame": 50, "expect": {"room": 1}},
                                           {"name": "b", "frame": 40, "expect": {"room": 1}}])
        past_end = route_doc(checkpoints=[{"name": "a", "frame": 101, "expect": {"room": 1}}])
        wram_final = route_doc(final={"slot": 1, "sram_expect": {"room": 1}})
        bad_spec = route_doc(checkpoints=[{"name": "a", "frame": 5, "expect": {"room": {"value": 1}}}])
        for doc in (bad_field, bad_order, past_end, wram_final, bad_spec):
            with self.assertRaises(rg.RegistryError):
                rg.load_registry(self.write([doc]))
        with self.assertRaises(rg.RegistryError):
            rg.load_registry(self.write([route_doc(), route_doc()]))

    def test_checked_in_registry_parses(self):
        _, routes = rg.load_registry(REGISTRY)
        ids = {r.id for r in routes}
        self.assertTrue({"d6_clear", "d2_tail_palace", "d3_kalyxo_ferry"} <= ids)
        for route in routes:
            self.assertTrue(route.checkpoints, route.id)
            self.assertTrue(route.expected_runtime_s, route.id)
            self.assertEqual(route.checkpoints[-1].frame <= route.frames, True)

    def test_load_tape_orders_hash_and_frame_total(self):
        tmp = Path(tempfile.mkdtemp())
        tape = tmp / "tape.json"
        tape.write_text(json.dumps({"inputs": [["", 60], ["Up,Right", 30], ["A", 0], ["", 10]],
                                    "nested": {"actions": [[60, ""], [40, "UP"]]}}))
        digest = hashlib.sha256(tape.read_bytes()).hexdigest()
        base = dict(id="t", title="t", tape_path=tape, tape_key="inputs", tape_order="button_frames",
                    tape_sha256=digest, frames=100, seed_path=tmp / "s", seed_sha256=None, checkpoints=[])
        self.assertEqual(rg.load_tape(rg.Route(**base)), [("", 60), ("Up,Right", 30), ("", 10)])
        swapped = rg.Route(**{**base, "tape_key": "nested.actions", "tape_order": "frames_button"})
        self.assertEqual(rg.load_tape(swapped), [("", 60), ("UP", 40)])
        with self.assertRaises(rg.RouteRefused):
            rg.load_tape(rg.Route(**{**base, "frames": 99}))
        with self.assertRaises(rg.RouteRefused):
            rg.load_tape(rg.Route(**{**base, "tape_sha256": "0" * 64}))


class CheckpointTests(unittest.TestCase):
    def test_spec_matching(self):
        n = rg.normalize_spec
        self.assertTrue(rg.spec_matches(0x98, n("0x98")))
        self.assertTrue(rg.spec_matches(0x98, n("$98")))
        self.assertFalse(rg.spec_matches(0x99, n(0x98)))
        self.assertTrue(rg.spec_matches(0x53, n({"mask": "0x40"})))
        self.assertFalse(rg.spec_matches(0x13, n({"mask": "0x40"})))
        self.assertTrue(rg.spec_matches(0x1000 | 0x0F, n({"mask": "0x1000", "value": "0x1000"})))
        self.assertTrue(rg.spec_matches(56, n({"min": 48, "max": 56})))
        self.assertFalse(rg.spec_matches(40, n({"min": 48})))
        self.assertTrue(rg.spec_matches(9, n([7, 9])))
        self.assertTrue(rg.spec_matches(3, n({"ne": 0x12})))

    def run_tracker(self, checkpoints, values_by_frame, end):
        tracker = rg.CheckpointTracker(checkpoints)
        for frame in range(1, end + 1):
            if tracker.window_open(frame):
                tracker.observe(frame, lambda name, f=frame: values_by_frame(f)[name])
        return tracker.finish(end, lambda name: values_by_frame(end)[name])

    def test_window_pass_with_delta_and_fail_with_mismatch(self):
        cps = [rg.Checkpoint("enter", 40, 5, {"room": {"eq": 0x98}}),
               rg.Checkpoint("boss", 70, 3, {"room": {"eq": 0xC8}, "hp": {"min": 1}})]

        def values(frame):
            return {"room": 0x98 if frame >= 43 else 0x36, "hp": 0 if frame >= 60 else 8}

        results = self.run_tracker(cps, values, 100)
        self.assertEqual(results[0]["status"], "pass")
        self.assertEqual(results[0]["matched_frame"], 43)
        self.assertEqual(results[0]["delta"], 3)
        self.assertEqual(results[1]["status"], "fail")
        self.assertEqual(results[1]["observed_at_frame"], {"room": 0x98, "hp": 0})
        self.assertEqual(set(results[1]["mismatch"]), {"room", "hp"})

    def test_prefers_nominal_frame_over_early_match(self):
        cps = [rg.Checkpoint("room", 50, 20, {"room": {"eq": 1}})]
        results = self.run_tracker(cps, lambda f: {"room": 1}, 100)
        self.assertEqual((results[0]["matched_frame"], results[0]["delta"]), (50, 0))
        # Matched early, gone by the nominal frame: still a pass, reported at the earliest match.
        results = self.run_tracker(cps, lambda f: {"room": 1 if 32 <= f < 45 else 2}, 100)
        self.assertEqual((results[0]["status"], results[0]["delta"]), ("pass", -18))

    def test_late_window_closes_at_tape_end(self):
        cps = [rg.Checkpoint("end", 100, 50, {"module": {"eq": 0}})]
        results = self.run_tracker(cps, lambda f: {"module": 7}, 100)
        self.assertEqual(results[0]["status"], "fail")
        results = self.run_tracker(cps, lambda f: {"module": 0 if f == 100 else 7}, 100)
        self.assertEqual(results[0]["status"], "pass")

    def test_save_fields_use_slot_offset(self):
        sram = bytearray(0x2000)
        sram[0xA00 + 0x37A] = 0x12      # slot 3 essences
        sram[0xA00 + 0x366:0xA00 + 0x368] = (0x0600).to_bytes(2, "little")
        expect = {"essences": rg.normalize_spec("0x12"), "bigkey": rg.normalize_spec({"mask": "0x0400"})}
        self.assertEqual(rg.check_save_fields(bytes(sram), 3, expect)["status"], "pass")
        bad = rg.check_save_fields(bytes(sram), 1, expect)
        self.assertEqual(bad["status"], "fail")
        self.assertEqual(bad["observed"]["essences"], 0)


def record(frames):
    """frames: list of (key, lag) per emulated frame -> compressed lag record via LagRecorder."""
    rec = rg.LagRecorder()
    nmi = 0
    for i, (key, lag) in enumerate(frames):
        if not lag:
            nmi = (nmi + 1) & 0xFF
        rec.record(i, key, nmi)
    return dict(frames=rec.frames, sequence=rec.sequence, lag_runs=rec.lag_runs)


class LagTests(unittest.TestCase):
    def test_recorder_uses_nmi_delta_and_compresses(self):
        frames = [("boot", 0)] * 10 + [("room:098", 1)] * 3 + [("room:098", 0)] * 7 + [("area:36", 1)] * 2
        rec = record(frames)
        self.assertEqual(rec["sequence"], [[0, "boot"], [10, "room:098"], [20, "area:36"]])
        self.assertEqual(rec["lag_runs"], [[10, 3], [20, 2]])

    def test_summary_windows_and_percentiles(self):
        # room A: 3 visits of 60 frames with 0, 6, 12 lag frames; room B no lag.
        frames = []
        for lag in (0, 6, 12):
            frames += [("room:00A", 1)] * lag + [("room:00A", 0)] * (60 - lag)
            frames += [("room:00B", 0)] * 30
        rec = record(frames)
        rooms = rg.summarize_lag(rec["sequence"], rec["lag_runs"], rec["frames"])
        a = rooms["room:00A"]
        self.assertEqual((a["visits"], a["frames"], a["lag_frames"], a["max"], a["max_streak"]), (3, 180, 18, 12, 12))
        self.assertEqual(a["p50"], 6.0)
        self.assertAlmostEqual(a["p99"], 11.88)
        self.assertEqual(rooms["room:00B"]["lag_frames"], 0)
        cut = rg.summarize_lag(rec["sequence"], rec["lag_runs"], rec["frames"], cutoff=95)
        self.assertEqual(cut["room:00A"]["lag_frames"], 6 - 1)  # second visit starts at 90, cut at 95

    def test_threshold_requires_both_relative_and_absolute(self):
        self.assertFalse(rg.exceeds(4, 6, 0.25, 2))    # +50% but only +2 frames
        self.assertTrue(rg.exceeds(4, 7, 0.25, 2))     # +75% and +3
        self.assertFalse(rg.exceeds(40, 49, 0.25, 2))  # +9 but only +22.5%
        self.assertTrue(rg.exceeds(40, 51, 0.25, 2))
        self.assertTrue(rg.exceeds(0, 3, 0.25, 2))     # new lag where there was none

    def test_compare_flags_regression_and_ignores_post_divergence(self):
        def build(extra_lag, diverge_to=None):
            frames = [("boot", 0)] * 100
            frames += [("room:0C8", 1)] * (4 + extra_lag) + [("room:0C8", 0)] * (196 - extra_lag)
            tail = diverge_to or "area:36"
            frames += [(tail, 1)] * 50 + [(tail, 0)] * 50
            return record(frames)

        base = build(0)
        same = rg.compare_lag(base, build(0))
        self.assertEqual(same["regressions"], [])
        self.assertIsNone(same["divergence"])
        worse = rg.compare_lag(base, build(10))
        self.assertEqual([r["location"] for r in worse["regressions"]], ["room:0C8"])
        self.assertIn("lag_frames", worse["regressions"][0]["failed_metrics"])
        self.assertEqual(worse["regressions"][0]["deltas"]["lag_frames"], 10)
        loose = rg.compare_lag(base, build(10), pct=5.0)
        self.assertEqual(loose["regressions"], [])
        diverged = rg.compare_lag(base, build(0, diverge_to="area:99"))
        self.assertEqual(diverged["divergence"]["frame"], 300)
        self.assertEqual(diverged["divergence"]["baseline"], [300, "area:36"])
        self.assertEqual(diverged["divergence"]["current"], [300, "area:99"])
        self.assertEqual(diverged["post_divergence_locations"], ["area:99"])
        self.assertEqual(diverged["regressions"], [])

    def test_divergence_by_frame_drift(self):
        base = [[0, "boot"], [1000, "room:104"], [5000, "area:36"]]
        self.assertIsNone(rg.find_divergence(base, [[0, "boot"], [1010, "room:104"], [5100, "area:36"]]))
        drift = rg.find_divergence(base, [[0, "boot"], [1010, "room:104"], [5300, "area:36"]])
        self.assertEqual(drift["index"], 2)
        short = rg.find_divergence(base, base[:2])
        self.assertEqual(short["current"], None)

    def test_exit_codes(self):
        self.assertEqual(rg.exit_code([{"status": "pass"}]), 0)
        self.assertEqual(rg.exit_code([{"status": "pass"}, {"status": "lag_regression"}]), 1)
        self.assertEqual(rg.exit_code([{"status": "fail"}, {"status": "refused"}]), 2)


if __name__ == "__main__":
    unittest.main()
