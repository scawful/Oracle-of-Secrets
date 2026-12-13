#!/usr/bin/env python3
"""Offline tests for Scripts/QA/route_gate.py (registry, checkpoints, lag math; no emulator)."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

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


class SegmentTests(unittest.TestCase):
    def make_route(self, resume_frames):
        cps = [rg.Checkpoint(f"cp{f}", f, 10, {"room": {"eq": 1}}) for f in (100, 250, 400, 600, 1000)]
        rps = [rg.ResumePoint(f"rp{f}", f, Path(f"/afs/rp{f}.srm"), None, {"room": {"eq": 1}}) for f in resume_frames]
        return rg.Route(id="r", title="r", tape_path=Path("/t"), tape_key="k", tape_order="button_frames",
                        tape_sha256=None, frames=1000, seed_path=Path("/s"), seed_sha256=None,
                        checkpoints=cps, resume_points=rps, slot=3)

    def test_plan_without_resume_points_is_one_cold_segment(self):
        (seg,) = rg.plan_segments(self.make_route([]))
        self.assertEqual((seg.name, seg.start, seg.end, seg.resume, seg.last), ("00_cold_boot", 0, 1000, None, True))
        self.assertEqual(len(seg.checkpoints), 5)

    def test_plan_splits_checkpoints_at_resume_frames(self):
        segs = rg.plan_segments(self.make_route([250, 610]))
        self.assertEqual([(s.name, s.start, s.end) for s in segs],
                         [("00_cold_boot", 0, 250), ("01_rp250", 250, 610), ("02_rp610", 610, 1000)])
        # A checkpoint on the resume frame closes the earlier segment.
        self.assertEqual([[c.frame for c in s.checkpoints] for s in segs], [[100, 250], [400, 600], [1000]])
        self.assertEqual([s.last for s in segs], [False, False, True])
        self.assertEqual(segs[1].resume.name, "rp250")
        # Overrun lets the 250 window (240..260) close; the last segment stops at the tape end.
        self.assertEqual(rg.segment_play_end(segs[0], 1000), 260)
        self.assertEqual(rg.segment_play_end(segs[2], 1000), 1000)

    def test_slice_tape(self):
        tape = [("", 100), ("A", 50), ("Up", 100)]
        self.assertEqual(rg.slice_tape(tape, 0, 250), tape)
        self.assertEqual(rg.slice_tape(tape, 120, 160), [("A", 30), ("Up", 10)])
        self.assertEqual(rg.slice_tape(tape, 150, 250), [("Up", 100)])
        self.assertEqual(sum(n for _, n in rg.slice_tape(tape, 37, 211)), 174)

    def test_slice_record_keeps_active_location_and_clips_runs(self):
        rec = dict(frames=1000, sequence=[[0, "boot"], [300, "room:098"], [700, "area:36"]],
                   lag_runs=[[10, 5], [295, 10], [690, 20]])
        cut = rg.slice_record(rec, 300, 700)
        self.assertEqual(cut["sequence"], [[300, "room:098"]])
        self.assertEqual(cut["lag_runs"], [[300, 5], [690, 10]])
        self.assertEqual(cut["frames"], 700)
        mid = rg.slice_record(rec, 500, 1000)
        self.assertEqual(mid["sequence"], [[500, "room:098"], [700, "area:36"]])
        rooms = rg.summarize_lag(mid["sequence"], mid["lag_runs"], mid["frames"])
        self.assertEqual(rooms["room:098"]["frames"], 200)
        self.assertEqual(rooms["room:098"]["lag_frames"], 10)

    def test_spawn_spec_and_check(self):
        state = dict(indoors=1, room=0x98, area=0x36, x=248, y=472)
        spec = rg.spawn_spec(state)
        self.assertEqual(spec, {"indoors": 1, "room": "0x098", "x": {"min": 244, "max": 252},
                                "y": {"min": 468, "max": 476}})
        parsed = rg.parse_expect(spec, "t")
        self.assertEqual(rg.spawn_check(dict(state, x=250), parsed)["status"], "pass")
        bad = rg.spawn_check(dict(state, room=0x104, x=2424), parsed)
        self.assertEqual(set(bad["mismatch"]), {"room", "x"})
        outdoor = rg.spawn_spec(dict(indoors=0, room=0x98, area=0x36, x=1, y=2))
        self.assertNotIn("room", outdoor)
        self.assertEqual(outdoor["area"], "0x36")

    def test_registry_resume_points(self):
        tmp = Path(tempfile.mkdtemp())
        doc = route_doc(resume_points=[{"name": "entry", "frame": 50, "sram": {"path": "${AFS}/x.srm", "sha256": "ab"},
                                        "spawn": {"room": "0x098", "x": {"min": 1, "max": 9}}}])
        (tmp / "r.json").write_text(json.dumps({"schema": rg.REGISTRY_SCHEMA, "routes": [doc]}))
        _, (route,) = rg.load_registry(tmp / "r.json")
        self.assertEqual(route.slot, 1)  # from final.slot
        self.assertEqual(route.resume_points[0].spawn["room"], {"eq": 0x98})
        self.assertEqual([s.name for s in rg.plan_segments(route)], ["00_cold_boot", "01_entry"])
        for bad in ([{"name": "a", "frame": 100, "sram": {"path": "p"}}],      # at the tape end
                    [{"name": "a", "frame": 60, "sram": {"path": "p"}},
                     {"name": "b", "frame": 40, "sram": {"path": "p"}}],     # not increasing
                    [{"name": "a", "frame": 60}]):                           # no battery
            (tmp / "b.json").write_text(json.dumps({"schema": rg.REGISTRY_SCHEMA,
                                                    "routes": [route_doc(resume_points=bad)]}))
            with self.assertRaises(rg.RegistryError):
                rg.load_registry(tmp / "b.json")

    def test_combine_segments_status_priority(self):
        route = self.make_route([])
        segs = [dict(index=1, segment="01", status="fail", reasons=["x"], wall_seconds=2),
                dict(index=0, segment="00", status="lag_regression", reasons=[], wall_seconds=1)]
        out = rg.combine_segments(route, segs)
        self.assertEqual((out["status"], out["wall_seconds"]), ("fail", 3))
        self.assertEqual([s["segment"] for s in out["segments"]], ["00", "01"])
        self.assertEqual(rg.combine_segments(route, segs[1:])["status"], "lag_regression")


class FormatV2Tests(unittest.TestCase):
    def write(self, routes):
        path = Path(tempfile.mkdtemp()) / "routes.json"
        path.write_text(json.dumps({"schema": rg.REGISTRY_SCHEMA, "routes": routes}))
        return path

    def v2(self, **overrides):
        doc = route_doc(id="fixture_v2", format="v2",
                        tape={"path": "${AFS}/fixture/tape.v2.json", "rows": 100, "tolerance_px": 6,
                              "rng_anchor": False})
        doc.update(overrides)
        return doc

    def test_v2_route_uses_rows_as_frames(self):
        _, (v1, v2) = rg.load_registry(self.write([route_doc(), self.v2()]))
        self.assertEqual((v1.format, v2.format), ("v1", "v2"))
        self.assertEqual((v2.frames, v2.tape_key, v2.tolerance_px, v2.rng_anchor), (100, "steps", 6, False))
        self.assertEqual(v2.checkpoints[1].frame, 90)
        self.assertTrue(v1.rng_anchor)

    def test_v2_route_rejects_bad_fields(self):
        cases = [self.v2(tape={"path": "x"}),                       # no rows
                 self.v2(format="v3"),
                 self.v2(resume_points=[{"name": "r", "frame": 5, "sram": {"path": "x"}}]),
                 self.v2(tape={"path": "x", "rows": 50})]           # checkpoint row 90 > 50 rows
        for doc in cases:
            with self.assertRaises(rg.RegistryError):
                rg.load_registry(self.write([doc]))

    def test_checked_in_v2_routes_point_at_their_tapes(self):
        _, routes = rg.load_registry(REGISTRY)
        for route in routes:
            if route.format == "v2":
                self.assertTrue(route.tape_sha256, route.id)
                self.assertTrue(route.earned_rom_sha256, route.id)
                self.assertEqual(route.resume_points, [])

    def test_evaluate_without_lag_record(self):
        route = rg.load_registry(self.write([self.v2()]))[1][0]
        raw = dict(rom_sha256="ab", wall_seconds=1.0, checkpoints=[dict(name="enter", status="pass", frame=40,
                                                                        matched_frame=41, delta=1)],
                   events=[], sram_sha256="cd", sram_hash_match=True, end_state={}, final=dict(status="pass",
                   mismatch={}), v2=dict(status="complete", first_divergence=None))
        res = rg.evaluate(route, raw, None, pct=0.25, abs_frames=2, update=False, baseline_dir=Path("."))
        self.assertEqual((res["status"], res["mode"], res["lag"]), ("pass", "v2", None))


class _FakePlanRuntime:
    """Minimal LakeSnesRuntime double for plan_resume_points and _reopen tests."""

    def __init__(self, rom_bytes: bytes, *, load_results: list[bool], mem: dict[int, int] | None = None,
                 sram: bytes = b""):
        self.rom_sha256 = hashlib.sha256(rom_bytes).hexdigest()
        self._load_results = list(load_results)
        self.mem = dict(mem or {})
        self.sram = bytes(sram)
        self.calls: list[tuple[str, object]] = []
        self.closed = False
        self.lib = types.SimpleNamespace(
            gauntlet_read_wram8=self._read_wram8,
            gauntlet_run_frame=self._run_frame,
        )

    def _check_open(self) -> int:
        return 1

    def _read_wram8(self, _ctx: int, addr: int) -> int:
        return self.mem.get(addr, 0) & 0xFF

    def _run_frame(self, _ctx: int, _stats: object) -> None:
        self.mem[0x7E001A] = (self.mem.get(0x7E001A, 0) + 1) & 0xFF

    def u8(self, addr: int) -> int:
        return self.mem.get(addr, 0) & 0xFF

    def u16(self, addr: int) -> int:
        return self.u8(addr) | (self.u8(addr + 1) << 8)

    def set_buttons(self, buttons: str) -> None:
        self.calls.append(("set_buttons", buttons))

    def load_sram(self, blob: bytes) -> bool:
        self.calls.append(("load_sram", len(blob)))
        ok = self._load_results.pop(0) if self._load_results else True
        if ok:
            self.sram = bytes(blob)
        return ok

    def read_sram(self) -> bytes:
        return self.sram

    def reset(self, *, hard: bool = True) -> None:
        self.calls.append(("reset", hard))

    def save_state(self) -> bytes:
        snap = b"fake-savestate-snapshot"
        rg.savestate_guard.register_live_snapshot(snap, rom_sha256=self.rom_sha256)
        self.calls.append(("save_state", len(snap)))
        return snap

    def load_state(self, blob: bytes) -> None:
        self.calls.append(("load_state", len(blob)))

    def boot_to_playable(self, **kwargs) -> None:
        self.calls.append(("boot_to_playable", kwargs))

    def close(self) -> None:
        self.closed = True


class LoadSramCheckTests(unittest.TestCase):
    def _settled_mem(self) -> dict[int, int]:
        return {
            0x7E0010: 0x07,
            0x7E0011: 0x00,
            0x7E0013: 0x0F,
            0x7E001B: 0x01,
            0x7E0020: 472 & 0xFF,
            0x7E0021: (472 >> 8) & 0xFF,
            0x7E0022: 248 & 0xFF,
            0x7E0023: (248 >> 8) & 0xFF,
            0x7E008A: 0x36,
            0x7E00A0: 0x98,
            0x7E00A1: 0x00,
            0x7E1CD8: 0x00,
            0x7EF37A: 0x53,
        }

    def _make_plan_fixture(self, tmp: Path, *, seed_bytes: bytes = b"\x00" * 16) -> rg.Route:
        tape = tmp / "tape.json"
        tape.write_text(json.dumps({"inputs": [["", 3]]}))
        seed = tmp / "seed.srm"
        seed.write_bytes(seed_bytes)
        return rg.Route(
            id="plan_fixture",
            title="plan_fixture",
            tape_path=tape,
            tape_key="inputs",
            tape_order="button_frames",
            tape_sha256=None,
            frames=3,
            seed_path=seed,
            seed_sha256=None,
            checkpoints=[rg.Checkpoint("cp1", 1, 0, {"room": {"eq": 0x98}})],
            reopen_slot=1,
            reopen_expect={"essences": {"eq": 0x53}},
            slot=1,
        )

    def test_plan_resume_points_seed_load_sram_false_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            rom_bytes = b"fake-rom-seed"
            route = self._make_plan_fixture(tmp, seed_bytes=b"\x00" * 16)
            rt1 = _FakePlanRuntime(rom_bytes, load_results=[False], mem=self._settled_mem())
            fake_lg = types.SimpleNamespace(LakeSnesRuntime=lambda _rom: rt1, GauntletFrameStats=ctypes.c_int)
            with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_lg}):
                with self.assertRaises(rg.RouteRefused) as ctx:
                    rg.plan_resume_points(route, rom_bytes, tmp / "out", guard_env=None)
            self.assertIn("load_sram", str(ctx.exception))
            self.assertIn("size=16", str(ctx.exception))
            self.assertEqual(rt1.calls, [("load_sram", 16)])
            self.assertTrue(rt1.closed)
            self.assertFalse((tmp / "out" / route.id / "plan.json").exists())

    def test_plan_resume_points_restore_load_sram_false_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            rom_bytes = b"fake-rom-restore"
            seed_bytes = b"\x00" * 16
            saved_battery = b"\x01" * 16
            route = self._make_plan_fixture(tmp, seed_bytes=seed_bytes)
            rt1 = _FakePlanRuntime(rom_bytes, load_results=[True, False], mem=self._settled_mem())
            created = []

            def make_rt(_rom):
                created.append(rt1)
                return rt1

            def fake_save_and_quit(rt):
                rt.sram = saved_battery
                return True

            fake_lg = types.SimpleNamespace(LakeSnesRuntime=make_rt, GauntletFrameStats=ctypes.c_int)
            with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_lg}):
                with mock.patch.object(rg, "_scripted_save_and_quit", side_effect=fake_save_and_quit):
                    with self.assertRaises(rg.RouteRefused) as ctx:
                        rg.plan_resume_points(route, rom_bytes, tmp / "out", guard_env=None)
            self.assertIn("restored SRAM", str(ctx.exception))
            self.assertIn("load_sram", str(ctx.exception))
            self.assertIn("size=16", str(ctx.exception))
            self.assertTrue(rt1.closed)
            self.assertEqual(len(created), 1)
            self.assertFalse((tmp / "out" / route.id / "plan.json").exists())

    def test_plan_resume_points_candidate_load_sram_false_rejects_and_true_keeps(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            rom_bytes = b"fake-rom-cand"
            seed_bytes = b"\x00" * 16
            saved_battery = b"\x01" * 16
            route = self._make_plan_fixture(tmp, seed_bytes=seed_bytes)

            def fake_save_and_quit(rt):
                rt.sram = saved_battery
                return True

            # Failing example: candidate load_sram returns False -> rejected loudly, never booted or written.
            rt1_fail = _FakePlanRuntime(rom_bytes, load_results=[True, True], mem=self._settled_mem())
            rt2_fail = _FakePlanRuntime(rom_bytes, load_results=[False], mem=self._settled_mem())
            rts_fail = iter([rt1_fail, rt2_fail])
            fake_lg_fail = types.SimpleNamespace(
                LakeSnesRuntime=lambda _rom: next(rts_fail), GauntletFrameStats=ctypes.c_int
            )
            with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_lg_fail}):
                with mock.patch.object(rg, "_scripted_save_and_quit", side_effect=fake_save_and_quit):
                    with mock.patch.object(rg, "_verify_resume", return_value={"status": "pass", "until": 3, "failed": []}):
                        plan_fail = rg.plan_resume_points(route, rom_bytes, tmp / "out_fail", guard_env=None)
            self.assertEqual(plan_fail["kept"], [])
            self.assertEqual(len(plan_fail["rejected"]), 1)
            rej = plan_fail["rejected"][0]
            self.assertEqual(rej["check"], "fail")
            self.assertIn("load_sram", rej["spawned"]["error"])
            self.assertIn("size=16", rej["spawned"]["error"])
            self.assertEqual(rej["mismatch"], rej["spawned"])
            self.assertEqual(rt2_fail.calls, [("load_sram", 16)])
            self.assertTrue(rt2_fail.closed)
            self.assertFalse((tmp / "out_fail" / route.id / "cp1.srm").exists())

            # Control: all load_sram calls return True -> candidate boots, verifies, and is kept.
            rt1_ok = _FakePlanRuntime(rom_bytes, load_results=[True, True], mem=self._settled_mem())
            rt2_ok = _FakePlanRuntime(rom_bytes, load_results=[True], mem=self._settled_mem())
            rts_ok = iter([rt1_ok, rt2_ok])
            fake_lg_ok = types.SimpleNamespace(
                LakeSnesRuntime=lambda _rom: next(rts_ok), GauntletFrameStats=ctypes.c_int
            )
            with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_lg_ok}):
                with mock.patch.object(rg, "_scripted_save_and_quit", side_effect=fake_save_and_quit):
                    with mock.patch.object(rg, "_verify_resume", return_value={"status": "pass", "until": 3, "failed": []}):
                        plan_ok = rg.plan_resume_points(route, rom_bytes, tmp / "out_ok", guard_env=None)
            self.assertEqual(plan_ok["rejected"], [])
            self.assertEqual(len(plan_ok["kept"]), 1)
            self.assertEqual(plan_ok["kept"][0]["name"], "cp1")
            self.assertTrue(any(c[0] == "boot_to_playable" for c in rt2_ok.calls))
            self.assertEqual((tmp / "out_ok" / route.id / "cp1.srm").read_bytes(), saved_battery)

    def test_reopen_load_sram_false_fails_and_true_passes(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            rom_bytes = b"fake-rom-reopen"
            route = self._make_plan_fixture(tmp)

            # Failing example: load_sram returns False -> fail without boot_to_playable even if mem matches.
            rt_fail = _FakePlanRuntime(rom_bytes, load_results=[False], mem=self._settled_mem())
            fake_lg_fail = types.SimpleNamespace(LakeSnesRuntime=lambda _rom: rt_fail)
            res_fail = rg._reopen(fake_lg_fail, rom_bytes, b"\x00" * 16, route, {})
            self.assertEqual(res_fail["status"], "fail")
            self.assertEqual(res_fail["slot"], 1)
            self.assertIn("load_sram", res_fail["error"])
            self.assertIn("size=16", res_fail["error"])
            self.assertEqual(rt_fail.calls, [("load_sram", 16)])
            self.assertTrue(rt_fail.closed)

            status, reasons = rg.semantic_status({"checkpoints": [], "reopen": res_fail})
            self.assertEqual(status, "fail")
            self.assertTrue(any("load_sram" in r for r in reasons))
            seg_eval = rg.evaluate_segment(
                route,
                dict(segment="00", index=0, start=0, end=3, resume=None, checkpoints=[], reopen=res_fail,
                     events=[], end_state={}, wall_seconds=0.1),
                None, pct=0.25, abs_frames=2,
            )
            self.assertEqual(seg_eval["status"], "fail")
            self.assertTrue(any("load_sram" in r for r in seg_eval["reasons"]))
            text = rg.format_text(
                [dict(route=route.id, status="fail", wall_seconds=0.1, reopen=res_fail, reasons=reasons)],
                "test.sfc",
            )
            self.assertIn("load_sram", text)

            # Control: load_sram returns True -> boots and reads expected reopen fields.
            rt_ok = _FakePlanRuntime(rom_bytes, load_results=[True], mem=self._settled_mem())
            fake_lg_ok = types.SimpleNamespace(LakeSnesRuntime=lambda _rom: rt_ok)
            res_ok = rg._reopen(fake_lg_ok, rom_bytes, b"\x00" * 0x2000, route, {})
            self.assertEqual(res_ok["status"], "pass")
            self.assertEqual(res_ok["observed"], {"essences": 0x53})
            self.assertEqual(res_ok["mismatch"], {})
            self.assertEqual(rt_ok.calls[0], ("load_sram", 0x2000))
            self.assertEqual(rt_ok.calls[1][0], "boot_to_playable")
            self.assertTrue(rt_ok.closed)


if __name__ == "__main__":
    unittest.main()
