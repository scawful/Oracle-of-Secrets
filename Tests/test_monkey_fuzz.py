#!/usr/bin/env python3
"""Offline tests for Scripts/QA/monkey_fuzz.py and the stuck/black-screen tripwires.

No emulator: input generation, dedupe and tripwire rules run on pure data.
"""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))

import monkey_fuzz as mf  # noqa: E402
import tripwires as tw  # noqa: E402

UP, DOWN, LEFT, RIGHT = (tw.DIRECTION_BITS[k] for k in ("UP", "DOWN", "LEFT", "RIGHT"))
CYCLE = (UP, DOWN, LEFT, RIGHT)


def _snap(frame: int, **kw) -> tw.FrameSnapshot:
    base = dict(frame=frame, module=0x07, sub=0, room=0x4A, area=0, link_x=100, link_y=200,
                input_mask=CYCLE[(frame // 20) % 4], hp=24, max_hp=24)
    base.update(kw)
    return tw.FrameSnapshot(**base)


def _monitor(**cfg) -> tw.TripwireMonitor:
    params = dict(enable_stuck=True, enable_black_screen=True, stuck_frames=300,
                  stuck_min_dir_frames=16, black_screen_frames=120)
    params.update(cfg)
    return tw.TripwireMonitor(tw.TripwireConfig(**params))


class InputGenerationTests(unittest.TestCase):
    def test_same_seed_same_stream(self):
        self.assertEqual(mf.generate_inputs(7, 4000), mf.generate_inputs(7, 4000))

    def test_prefix_stable_across_lengths(self):
        # Per-button streams are independent, so a shorter run is a prefix of a longer one
        # for the direction track; full masks agree wherever both schedules fit.
        short, long = mf.generate_inputs(3, 1000), mf.generate_inputs(3, 3000)
        self.assertEqual(short[:500], long[:500])

    def test_different_seeds_differ(self):
        self.assertNotEqual(mf.generate_inputs(0, 2000), mf.generate_inputs(1, 2000))

    def test_masks_are_valid_and_varied(self):
        masks = mf.generate_inputs(11, 20000)
        self.assertTrue(all(0 <= m < (1 << 12) for m in masks))
        used = 0
        for m in masks:
            used |= m
        for name in ("B", "Y", "A", "START", "X", "UP", "DOWN", "LEFT", "RIGHT", "L", "R"):
            self.assertTrue(used & mf.BIT[name], name)
        b_frames = sum(1 for m in masks if m & mf.BIT["B"])
        start_frames = sum(1 for m in masks if m & mf.BIT["START"])
        self.assertGreater(b_frames, start_frames * 5)
        # Never left/right or up/down at once.
        self.assertFalse(any((m & UP and m & DOWN) or (m & LEFT and m & RIGHT) for m in masks))

    def test_parse_seeds(self):
        self.assertEqual(mf.parse_seeds("4"), [0, 1, 2, 3])
        self.assertEqual(mf.parse_seeds("5-7"), [5, 6, 7])
        self.assertEqual(mf.parse_seeds("5-5"), [5])
        self.assertEqual(mf.parse_seeds("3,9"), [3, 9])
        with self.assertRaises(ValueError):
            mf.parse_seeds("x")

    def test_empty_batches_are_invalid_but_seed_zero_is_replayable(self):
        for token in ("0", "00", "  0  ", " 000 ", "", " , ", "2-1"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                mf.parse_seeds(token)
        self.assertEqual(mf.parse_seeds("1"), [0])
        self.assertEqual(mf.parse_seeds(" 03 "), [0, 1, 2])
        self.assertEqual(mf.parse_seeds("0-0"), [0])
        self.assertEqual(mf.parse_seeds("0-2,5"), [0, 1, 2, 5])
        self.assertEqual(mf.parse_seeds("4,0,3"), [4, 0, 3])

    def test_input_tail_run_length(self):
        masks = [0, 0, 1, 1, 1, 2]
        tail = mf.input_tail(masks, 6, length=5)
        self.assertEqual([(r["frame"], r["frames"], r["mask"]) for r in tail], [(2, 1, 0), (3, 3, 1), (6, 1, 2)])
        self.assertEqual(tail[1]["buttons"], ["B"])

    def test_state_spec_names(self):
        self.assertEqual(mf.split_state_spec("ow=sram:/x/y.srm@overworld:0x104:0x33"),
                         ("ow", "sram:/x/y.srm@overworld:0x104:0x33"))
        name, spec = mf.split_state_spec("/tmp/a/arrive66.lssf")
        self.assertEqual((name, spec), ("arrive66", "/tmp/a/arrive66.lssf"))


class DedupeTests(unittest.TestCase):
    def _rec(self, **kw):
        rec = dict(tripwire="stuck", start="d1", seed=0, frame=100, indoors=1, room=0x4A, area=0, pc="$0AB123")
        rec.update(kw)
        return rec

    def test_key_uses_room_indoors_area_outdoors(self):
        self.assertEqual(mf.dedupe_key(self._rec()), ("stuck", "room:0x04A", "$0AB100"))
        self.assertEqual(mf.dedupe_key(self._rec(indoors=0, area=0x33)), ("stuck", "area:0x33", "$0AB100"))

    def test_same_page_merges_other_page_splits(self):
        hits = [
            self._rec(seed=2, pc="$0AB1F0"),
            self._rec(seed=1, pc="$0AB105"),
            self._rec(seed=3, pc="$0AB205"),
            self._rec(seed=4, tripwire="black_screen"),
            self._rec(seed=5, room=0x4B),
        ]
        groups = mf.dedupe_hits(hits)
        self.assertEqual(len(groups), 4)
        merged = next(g for g in groups if g["pc_bucket"] == "$0AB100" and g["tripwire"] == "stuck"
                      and g["location"] == "room:0x04A")
        self.assertEqual(merged["count"], 2)
        self.assertEqual(merged["first"]["seed"], 1)  # lowest seed reported first

    def test_pc_bucket_formats(self):
        self.assertEqual(mf.pc_bucket(0x008034), "$008000")
        self.assertEqual(mf.pc_bucket("0x1234FF"), "$123400")
        self.assertEqual(mf.pc_bucket(None), "?")


class StuckTripwireTests(unittest.TestCase):
    def test_fires_when_frozen_under_all_directions(self):
        mon = _monitor()
        hit = None
        for f in range(1, 400):
            hit = mon.check_frame(_snap(f))
            if hit:
                break
        self.assertIsNotNone(hit)
        self.assertEqual(hit.name, tw.TRIPWIRE_STUCK)
        self.assertEqual(hit.frame, 300)
        self.assertEqual(hit.details["room"], 0x4A)

    def test_movement_resets_streak(self):
        mon = _monitor()
        for f in range(1, 1000):
            self.assertIsNone(mon.check_frame(_snap(f, link_x=100 + (f // 250))))

    def test_requires_every_direction(self):
        mon = _monitor()
        for f in range(1, 1000):
            mask = UP if f % 2 else LEFT  # never Down/Right: a corner, not a softlock
            self.assertIsNone(mon.check_frame(_snap(f, input_mask=mask)))

    def test_dialog_menu_and_transitions_exempt(self):
        for kw in ({"module": 0x0E}, {"msg_sub": 1}, {"sub": 2}, {"module": 0x12}):
            mon = _monitor()
            for f in range(1, 800):
                self.assertIsNone(mon.check_frame(_snap(f, **kw)), kw)

    def test_unknown_input_never_counts(self):
        mon = _monitor()
        for f in range(1, 800):
            self.assertIsNone(mon.check_frame(_snap(f, input_mask=None)))

    def test_off_by_default(self):
        mon = tw.TripwireMonitor(tw.TripwireConfig())
        for f in range(1, 2000):
            self.assertIsNone(mon.check_frame(_snap(f)))

    def test_discontinuity_resets(self):
        mon = _monitor()
        for f in range(1, 299):
            mon.check_frame(_snap(f))
        mon.notify_discontinuity()
        for f in range(299, 500):
            self.assertIsNone(mon.check_frame(_snap(f)))


class BlackScreenTripwireTests(unittest.TestCase):
    def test_fires_after_limit(self):
        mon = _monitor(enable_stuck=False)
        hit = None
        for f in range(1, 300):
            hit = mon.check_frame(_snap(f, forced_blank=True, brightness=0, sub=5))
            if hit:
                break
        self.assertIsNotNone(hit)
        self.assertEqual(hit.name, tw.TRIPWIRE_BLACK_SCREEN)
        self.assertEqual(hit.frame, 121)

    def test_short_blanks_and_lit_frames_ok(self):
        mon = _monitor(enable_stuck=False)
        for f in range(1, 2000):
            dark = (f % 200) < 100
            self.assertIsNone(mon.check_frame(_snap(f, forced_blank=dark, brightness=0 if dark else 15)))

    def test_title_and_unknown_exempt(self):
        mon = _monitor(enable_stuck=False)
        for f in range(1, 500):
            self.assertIsNone(mon.check_frame(_snap(f, module=0x00, forced_blank=True, brightness=0)))
        mon = _monitor(enable_stuck=False)
        for f in range(1, 500):
            self.assertIsNone(mon.check_frame(_snap(f, forced_blank=None, brightness=None)))

    def test_fuzz_config_enables_new_rules(self):
        cfg = mf.make_monitor_config(None)
        self.assertTrue(cfg.enable_stuck and cfg.enable_black_screen)
        self.assertTrue(cfg.enable_module_zero and cfg.enable_pc_range and cfg.enable_spc_hang)
        self.assertTrue(cfg.enable_aa1_change and cfg.enable_oam_overflow and cfg.enable_ee_change)
        self.assertTrue(cfg.enable_hp_drop)


class LoadSramTests(unittest.TestCase):
    def _make_runtime(self, *, load_sram_ok: bool):
        class _FakeRuntime:
            def __init__(self) -> None:
                self.sram_loads: list[bytes] = []
                self.boot_calls: list[tuple[bool, bool]] = []
                self.warps: list[tuple[str, int, int | None]] = []

            def load_sram(self, data: bytes) -> bool:
                self.sram_loads.append(bytes(data))
                return load_sram_ok

            def boot_to_playable(self, *, use_cache: bool = True, seed_sram: bool = True) -> None:
                self.boot_calls.append((use_cache, seed_sram))

            def enter_entrance(self, ent: int, room: int | None = None) -> None:
                self.warps.append(("entrance", ent, room))

            def load_overworld(self, via: int, area: int | None = None) -> None:
                self.warps.append(("overworld", via, area))

        return _FakeRuntime()

    def test_prepare_start_state_sram_false_refuses_before_boot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srm = Path(tmp) / "bad.srm"
            srm.write_bytes(b"\xCC" * 256)
            rt = self._make_runtime(load_sram_ok=False)
            with self.assertRaises(RuntimeError) as ctx:
                mf.prepare_start_state(rt, f"sram:{srm}@entrance:0x26:0x4A", b"\x00" * 64)
            self.assertIn("load_sram returned False", str(ctx.exception))
            self.assertIn("size=256", str(ctx.exception))
            self.assertEqual(len(rt.sram_loads), 1)
            self.assertEqual(rt.boot_calls, [])
            self.assertEqual(rt.warps, [])

    def test_prepare_start_state_sram_true_boots_and_warps_control(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srm = Path(tmp) / "ok.srm"
            blob = b"\xDD" * 256
            srm.write_bytes(blob)
            rt = self._make_runtime(load_sram_ok=True)
            meta = mf.prepare_start_state(rt, f"sram:{srm}@entrance:0x26:0x4A", b"\x00" * 64)
            self.assertEqual(meta["sram"], str(srm.resolve()))
            self.assertEqual(meta["sram_sha256"], hashlib.sha256(blob).hexdigest())
            self.assertEqual(meta["provenance"], "warp")
            self.assertEqual(rt.boot_calls, [(False, False)])
            self.assertEqual(rt.warps, [("entrance", 0x26, 0x4A)])


if __name__ == "__main__":
    unittest.main()
