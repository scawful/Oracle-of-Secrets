"""Offline tests for Scripts/QA/route_tape.py (tape v2). No emulator: a fake game
models lag frames, walking, and a door transition whose length varies by build."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))

import route_tape as rtp  # noqa: E402

RIGHT, LEFT, A = 128, 64, 256


class FakeGame:
    """Overworld area $33 (module 9). Walking RIGHT moves x by `speed` per game frame.
    Reaching x >= door starts a scroll (module 9 sub 1) lasting `scroll` game frames that
    lands in area $34 at x = 0. Every `lag_every`-th hardware frame is a lag frame.
    The seed advances seed*2 + frame each game frame (the pinned GetRandomInt)."""

    def __init__(self, *, lag_every=0, scroll=5, speed=1, door=10, never_scroll=False):
        self.mem = {rtp.A_MODULE: 9, rtp.A_SUB: 0, rtp.A_BRIGHT: 0x0F, rtp.A_FRAME: 0,
                    rtp.A_INDOORS: 0, rtp.A_AREA: 0x33, rtp.A_SEED: 0}
        self.x, self.y = 0, 100
        self.mask = 0
        self.hw = 0
        self.lag_every, self.scroll, self.speed, self.door = lag_every, scroll, speed, door
        self.never_scroll = never_scroll
        self.left = 0
        self.writes = []

    # adapter interface
    def r8(self, addr):
        if addr in (rtp.A_X, rtp.A_X + 1):
            return (self.x >> (8 * (addr - rtp.A_X))) & 0xFF
        if addr in (rtp.A_Y, rtp.A_Y + 1):
            return (self.y >> (8 * (addr - rtp.A_Y))) & 0xFF
        return self.mem.get(addr, 0)

    def r16(self, addr):
        return self.r8(addr) | self.r8(addr + 1) << 8

    def w8(self, addr, value):
        self.writes.append((addr, value))
        self.mem[addr] = value & 0xFF

    def set_mask(self, mask):
        self.mask = mask

    def save(self):
        return json.dumps([self.mem, self.x, self.y, self.left])

    def load(self, blob):
        mem, self.x, self.y, self.left = json.loads(blob)
        self.mem = {int(k): v for k, v in mem.items()}

    def frame(self):
        self.hw += 1
        if self.lag_every and self.hw % self.lag_every == 0:
            return
        self.game_frame(self.mask)

    def game_frame(self, pad):
        m = self.mem
        m[rtp.A_FRAME] = (m[rtp.A_FRAME] + 1) & 0xFF
        m[rtp.A_SEED] = (m[rtp.A_SEED] * 2 + m[rtp.A_FRAME]) & 0xFF
        if m[rtp.A_SUB]:
            self.left -= 1
            if self.left <= 0:
                m[rtp.A_SUB], m[rtp.A_AREA], self.x = 0, 0x34, 0
            return
        if pad & RIGHT:
            self.x += self.speed
        if pad & LEFT:
            self.x -= self.speed
        if self.x >= self.door and m[rtp.A_AREA] == 0x33 and not self.never_scroll:
            m[rtp.A_SUB], self.left = 1, self.scroll


class LatchedGame(FakeGame):
    """The ALTTP NMI handshake as LakeSnes runs it. The NMI at the start of a hardware
    frame reads the pad held through the previous hardware frame, but only when the
    main loop is idle ($12 = 0); the main loop then ticks $1A and runs the game frame.
    Game frames whose counter is a multiple of `lag_every` overrun into the next
    hardware frame ($12 = 1 at its end; that frame's NMI is a lag NMI and reads nothing)."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.latch, self.busy = 0, False
        self.mem[rtp.A_NMI_FLAG] = 0

    def frame(self):
        self.hw += 1
        if self.busy:
            self.busy = False             # lag NMI: no read; the main loop finishes the frame
        else:
            self.game_frame(self.latch)
            self.busy = bool(self.lag_every) and self.mem[rtp.A_FRAME] % self.lag_every == 0
        self.mem[rtp.A_NMI_FLAG] = int(self.busy)
        self.latch = self.mask

    def save(self):
        return json.dumps([self.mem, self.x, self.y, self.left, self.latch, self.busy])

    def load(self, blob):
        mem, self.x, self.y, self.left, self.latch, self.busy = json.loads(blob)
        self.mem = {int(k): v for k, v in mem.items()}


def record(game, masks, pad_timing=rtp.PAD_TICK):
    eng = rtp.Engine(game, pad_timing=pad_timing)
    for m in masks:
        eng.drive(m)
    return eng


class PureLogicTests(unittest.TestCase):
    def test_masks(self):
        self.assertEqual(rtp.mask_of("RIGHT+A"), RIGHT | A)
        self.assertEqual(rtp.mask_of("Up,Left"), 16 | 64)
        self.assertEqual(rtp.mask_of(""), 0)
        self.assertEqual(rtp.buttons_of(RIGHT | A), "RIGHT+A")
        with self.assertRaises(rtp.TapeError):
            rtp.mask_of("TURBO")

    def test_phase(self):
        self.assertEqual(rtp.phase(0x07, 0, 0x0F), "play")
        self.assertEqual(rtp.phase(0x09, 0x01, 0x0F), "transition")
        self.assertEqual(rtp.phase(0x07, 0, 0x08), "transition")   # fade-in
        self.assertEqual(rtp.phase(0x06, 0, 0x0F), "transition")   # dungeon load
        self.assertEqual(rtp.phase(0x0E, 0x02, 0x0F), "play")      # text box: input matters
        self.assertEqual(rtp.phase(0x00, 0, 0x0F), "end")

    def test_compare_key_tolerance(self):
        exp = rtp.Key(7, 1, 0x98, 100, 200)
        self.assertIsNone(rtp.compare_key(exp, rtp.Key(7, 1, 0x98, 104, 196), 4))
        self.assertEqual(rtp.compare_key(exp, rtp.Key(7, 1, 0x98, 105, 200), 4), {"x": [100, 105]})
        self.assertEqual(rtp.compare_key(exp, rtp.Key(7, 1, 0x99, 100, 200), 4), {"loc": [0x98, 0x99]})
        self.assertEqual(rtp.compare_key(exp, rtp.Key(0x0E, 1, 0x98, 100, 200), 99), {"module": [7, 0x0E]})

    def test_validate_rows(self):
        rtp.validate_steps([[0, 7, 1, 0x98, 1, 2], {"t": 0, "n": 3, "to": [7, 1, 0x99, 1, 2], "rng": [1, 2]}])
        for bad in ([[0, 7, 1]], [{"t": 0, "n": 0, "to": [7, 1, 2, 3, 4]}], [{"t": 0, "n": 2, "to": [7, 1]}],
                    [{"t": 0, "n": 2, "to": [7, 1, 2, 3, 4], "rng": [1]}]):
            with self.assertRaises(rtp.TapeError):
                rtp.validate_steps(bad)
        self.assertEqual(rtp.game_frames([[0, 7, 1, 1, 1, 1], {"t": 0, "n": 9, "to": [7, 1, 1, 1, 1]}]), 10)

    def test_steps_from_observations_collapses_lag_and_transitions(self):
        def f(frame, module=9, sub=0, x=0, mask=RIGHT, area=0x33):
            return dict(mask=mask, frame=frame, module=module, sub=sub, bright=0x0F, indoors=0, loc=area,
                        x=x, y=5, seed=frame * 3)
        frames = [f(0), f(1, x=1), f(1, x=1, mask=0),  # lag frame dropped
                  f(2, x=2, sub=1),                    # this game frame starts a scroll
                  f(3, sub=1, mask=0), f(4, sub=1, mask=0), f(5, x=0, area=0x34, mask=0),
                  f(6, x=1, area=0x34)]
        rows = rtp.steps_from_observations(frames)
        self.assertEqual(rows[0], [RIGHT, 9, 0, 0x33, 1, 5])
        self.assertEqual(rows[1], [RIGHT, 9, 0, 0x33, 2, 5])
        self.assertEqual(rows[2], {"t": 0, "n": 3, "to": [9, 0, 0x34, 0, 5], "rng": [15, 5]})
        self.assertEqual(rows[3], [RIGHT, 9, 0, 0x34, 1, 5])

    def test_checkpoint_marker_in_order(self):
        cps = [dict(name="a", expect={"room": 1}), dict(name="b", expect={"room": 2})]
        mk = rtp.CheckpointMarker(cps, lambda exp, read: all(read(k) == v for k, v in exp.items()))
        for step, room in enumerate([0, 2, 1, 1, 2], start=1):
            mk.observe(step, lambda name, r=room: r)
        self.assertEqual([(m["name"], m["frame"]) for m in mk.marked], [("a", 3), ("b", 5)])

    def test_doc_roundtrip_and_sha(self):
        steps = [[RIGHT, 9, 0, 0x33, 1, 5], {"t": RIGHT, "n": 3, "to": [9, 0, 0x34, 0, 5], "rng": [1, 2]}]
        doc = rtp.make_doc(route="r", rom_sha256="00", start=dict(sram_path="x", slot=1), steps=steps)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t.json"
            p.write_text(rtp.dump_doc(doc))
            back = rtp.load_doc(p, rtp.sha256_bytes(p.read_bytes()))
            self.assertEqual(back["steps"], steps)
            self.assertEqual(back["game_frames"], 4)
            with self.assertRaises(rtp.TapeError):
                rtp.load_doc(p, "0" * 64)


class EngineTests(unittest.TestCase):
    def test_lag_frames_hold_the_input(self):
        g = FakeGame(lag_every=3, door=99)
        eng = record(g, [RIGHT] * 6)
        self.assertEqual(g.x, 6)
        self.assertEqual(len(eng.rows), 6)
        self.assertEqual(eng.lag_frames, 2)
        self.assertEqual(eng.hw_frames, 8)

    def test_stall_is_reported(self):
        g = FakeGame(lag_every=1)
        with self.assertRaises(rtp.Stall):
            rtp.Engine(g, max_lag=5).tick(0)

    def test_record_collapses_transition(self):
        eng = record(FakeGame(scroll=5), [RIGHT] * 12)
        kinds = ["T" if rtp.is_transition(r) else "p" for r in eng.rows]
        self.assertEqual(kinds, ["p"] * 10 + ["T", "p", "p"])
        self.assertEqual(eng.rows[10]["n"], 5)
        self.assertEqual(eng.rows[10]["to"][2], 0x34)

    def test_replay_survives_other_lag_and_transition_length(self):
        rec = record(FakeGame(scroll=5), [RIGHT] * 12 + [LEFT] * 3)
        other = rtp.Engine(FakeGame(scroll=9, lag_every=4))
        res = rtp.replay_steps(other, rec.rows, tol=0)
        self.assertEqual(res["status"], "complete")
        self.assertIsNone(res["first_divergence"])
        self.assertEqual(res["transitions"], dict(count=1, length_delta=4, max_abs_delta=4, not_started=0))
        self.assertGreater(res["lag_frames"], 0)
        # The longer scroll left the seed/counter elsewhere; the anchor restored them once.
        self.assertEqual(res["rng_anchor"], dict(enabled=True, applied=1, changed=1))
        self.assertEqual(other.emu.r8(rtp.A_FRAME), rec.emu.r8(rtp.A_FRAME))
        self.assertEqual(other.emu.r8(rtp.A_SEED), rec.emu.r8(rtp.A_SEED))

    def test_replay_without_anchor_keeps_build_counter(self):
        rec = record(FakeGame(scroll=5), [RIGHT] * 12)
        other = rtp.Engine(FakeGame(scroll=9))
        res = rtp.replay_steps(other, rec.rows, tol=0, rng_anchor=False)
        self.assertEqual(res["rng_anchor"]["applied"], 0)
        self.assertNotEqual(other.emu.r8(rtp.A_FRAME), rec.emu.r8(rtp.A_FRAME))

    def test_same_build_replay_is_identical(self):
        rec = record(FakeGame(scroll=5, lag_every=7), [RIGHT] * 12 + [0, A, LEFT])
        again = rtp.Engine(FakeGame(scroll=5, lag_every=7))
        res = rtp.replay_steps(again, rec.rows, tol=0)
        self.assertIsNone(res["first_divergence"])
        self.assertEqual(again.rows, rec.rows)
        self.assertEqual(res["rng_anchor"]["changed"], 0)

    def test_first_out_of_tolerance_row_is_reported(self):
        rec = record(FakeGame(door=99), [RIGHT] * 8)
        res = rtp.replay_steps(rtp.Engine(FakeGame(door=99, speed=2)), rec.rows, tol=3)
        # expected x = i+1, observed 2(i+1): first |dx| > 3 at the 4th row (x 4 vs 8)
        self.assertEqual(res["first_divergence"]["step"], 3)
        self.assertEqual(res["first_divergence"]["diff"], {"x": [4, 8]})
        self.assertEqual(res["mismatched_rows"], 5)
        self.assertEqual(res["status"], "complete")

    def test_transition_that_never_starts_is_counted(self):
        rec = record(FakeGame(scroll=5), [RIGHT] * 12)
        res = rtp.replay_steps(rtp.Engine(FakeGame(never_scroll=True)), rec.rows, tol=4)
        self.assertEqual(res["transitions"]["not_started"], 1)
        self.assertEqual(res["first_divergence"]["kind"], "transition")
        self.assertIn("loc", res["first_divergence"]["diff"])

    def test_transition_pad_sequence_is_replayed_and_trimmed(self):
        g = FakeGame(scroll=4)
        eng = rtp.Engine(g)
        for _ in range(10):
            eng.step(RIGHT)
        eng.transition(0, limit=50, seq=[RIGHT, 0, A])
        row = eng.rows[-1]
        self.assertEqual(row["seq"], [[RIGHT, 1], [0, 1], [A, 2]])   # last pad held past the end
        self.assertEqual(rtp.transition_masks(row), [RIGHT, 0, A, A])
        uniform = rtp.transition_row(A, 3, rtp.Key(9, 0, 1, 2, 3), 0, 0, [A, A, A])
        self.assertNotIn("seq", uniform)
        self.assertEqual(rtp.transition_masks(uniform), [A])
        # A shorter transition on another build drops the extra pads.
        other = rtp.Engine(FakeGame(scroll=2))
        res = rtp.replay_steps(other, eng.rows, tol=0)
        self.assertEqual(res["transitions"]["length_delta"], -2)
        self.assertEqual(other.rows[-1]["seq"], [[RIGHT, 1], [0, 1]])
        with self.assertRaises(rtp.TapeError):
            rtp.validate_steps([dict(row, seq=[[A, 0]])])

    def test_on_row_counts_steps(self):
        rec = record(FakeGame(scroll=5), [RIGHT] * 12)
        seen = []
        rtp.replay_steps(rtp.Engine(FakeGame(scroll=5)), rec.rows, on_row=seen.append)
        self.assertEqual(seen, list(range(1, len(rec.rows) + 1)))

    # A walk with pad changes and a door, used by the pad-timing tests below.
    WALK = [RIGHT] * 3 + [0] + [RIGHT] * 2 + [LEFT, 0, RIGHT, RIGHT, 0, RIGHT] + [RIGHT] * 8 + [0, LEFT, LEFT]

    def test_tick_timing_drops_a_pad_when_lag_changes(self):
        # The original engine: after a lag frame the game reads the current step's pad
        # and the previous one is never read, so a build with other lag desyncs.
        rec = record(LatchedGame(door=99, lag_every=3), self.WALK)
        res = rtp.replay_steps(rtp.Engine(LatchedGame(door=99)), rec.rows, tol=0)
        self.assertIsNotNone(res["first_divergence"])

    def test_read_timing_replays_across_lag_patterns(self):
        rec = record(LatchedGame(scroll=5, lag_every=3), self.WALK, pad_timing=rtp.PAD_READ)
        self.assertGreater(rec.lag_frames, 0)
        for lag_every in (0, 2, 5):
            other = rtp.Engine(LatchedGame(scroll=5, lag_every=lag_every), pad_timing=rtp.PAD_READ)
            res = rtp.replay_steps(other, rec.rows, tol=0)
            self.assertIsNone(res["first_divergence"], lag_every)
            self.assertEqual((other.emu.x, other.emu.mem[rtp.A_AREA]), (rec.emu.x, rec.emu.mem[rtp.A_AREA]))
            self.assertEqual(other.rows, rec.rows)

    def test_read_timing_step_pad_reaches_the_next_game_frame(self):
        g = LatchedGame(door=99, lag_every=2)
        eng = rtp.Engine(g, pad_timing=rtp.PAD_READ)
        xs = [eng.step(m).x for m in (RIGHT, 0, RIGHT, RIGHT, 0, 0)]
        self.assertEqual(xs, [0, 1, 1, 2, 3, 3])     # each pad moves Link one game frame later
        self.assertEqual(g.mem[rtp.A_NMI_FLAG], 0)   # every step ends with the main loop idle
        self.assertEqual(eng.lag_frames, 3)          # frames 2, 4, 6 overran by one hardware frame

    def test_pad_timing_is_stored_and_validated(self):
        rec = record(LatchedGame(scroll=5), self.WALK, pad_timing=rtp.PAD_READ)
        doc = rtp.make_doc(route="t", rom_sha256="0" * 64, start={}, steps=rec.rows, pad_timing=rtp.PAD_READ)
        self.assertEqual(rtp.pad_timing_of(doc), rtp.PAD_READ)
        legacy = rtp.make_doc(route="t", rom_sha256="0" * 64, start={}, steps=rec.rows)
        self.assertNotIn("pad_timing", legacy)
        self.assertEqual(rtp.pad_timing_of(legacy), rtp.PAD_TICK)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.json"
            p.write_text(rtp.dump_doc(dict(doc, pad_timing="frame")))
            with self.assertRaises(rtp.TapeError):
                rtp.load_doc(p)
        with self.assertRaises(rtp.TapeError):
            rtp.Engine(LatchedGame(), pad_timing="frame")

    def test_hw_inputs_accepts_both_pair_orders(self):
        gate = [["", 2], ["RIGHT+A", 3]]          # route_gate inputs: [buttons, count]
        pilot = [[2, ""], [3, "RIGHT+A"]]         # pilot actions (proof_tape.json): [count, buttons]
        want = [0, 0, RIGHT | A, RIGHT | A, RIGHT | A]
        self.assertEqual(rtp.hw_inputs(gate), want)
        self.assertEqual(rtp.hw_inputs(pilot), want)
        self.assertEqual(rtp.hw_inputs([[0, "UP"]]), [])
        self.assertEqual(rtp.hw_inputs([[RIGHT, 2]]), [RIGHT, RIGHT])   # two ints: [mask, count]
        for bad in ([["UP"]], [["UP", -1]], [["UP", "2"]], [["JUMP", 1]]):
            with self.assertRaises(rtp.TapeError):
                rtp.hw_inputs(bad)

    def test_end_state_and_compare_end(self):
        g = FakeGame(door=99)
        g.mem.update({0x7EF36D: 6, 0x7EF36C: 48, 0x7EF36F: 1, rtp.A_INDOORS: 1})
        g.mem.update({rtp.A_ROOM: 0x36, rtp.A_ROOM + 1: 0})
        g.mem.update({0x7EF06C: 0x0F, 0x7EF06D: 0x84})   # room $36 flags (low nibble = quadrants)
        eng = rtp.Engine(g)
        eng.drive(RIGHT)
        end = rtp.end_state(g)
        self.assertEqual(end["key"], [9, 1, 0x36, 1, 100])
        self.assertEqual((end["hp"], end["max_hp"], end["keys"], end["rupees"]), (6, 48, 1, 0))
        self.assertEqual(end["room_flags"], 0x8400)
        self.assertIsNone(rtp.compare_end(end, end, 0))
        moved = dict(end, key=[9, 1, 0x36, 4, 100])
        self.assertIsNone(rtp.compare_end(end, moved, 4))
        self.assertEqual(rtp.compare_end(end, moved, 2), {"key": [end["key"], moved["key"]]})
        self.assertEqual(rtp.compare_end({"hp": 6}, dict(end, hp=4), 4), {"hp": [6, 4]})
        g.mem[rtp.A_INDOORS] = 0
        self.assertIsNone(rtp.end_state(g)["room_flags"])

    def test_doc_end_block_roundtrip(self):
        rec = record(FakeGame(scroll=5), [RIGHT] * 12)
        end = rtp.end_state(rec.emu)
        doc = rtp.make_doc(route="t", rom_sha256="0" * 64, start={}, steps=rec.rows, end=end)
        self.assertEqual(list(doc)[-1], "steps")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.json"
            p.write_text(rtp.dump_doc(doc))
            self.assertEqual(rtp.load_doc(p)["end"], end)
        self.assertNotIn("end", rtp.make_doc(route="t", rom_sha256="0" * 64, start={}, steps=rec.rows))

    def test_mark_restore(self):
        g = FakeGame(door=99)
        eng = rtp.Engine(g)
        eng.drive(RIGHT)
        m = eng.mark()
        eng.drive(RIGHT)
        eng.drive(RIGHT)
        eng.restore(m)
        self.assertEqual((g.x, len(eng.rows)), (1, 1))


class _FakeObserveRuntime:
    def __init__(self, *, load_sram_ok: bool, rom_sha256: str = "a" * 64):
        self.load_sram_ok = load_sram_ok
        self.rom_sha256 = rom_sha256
        self.calls: list[tuple[str, object]] = []
        self.closed = False

    def load_sram(self, blob: bytes) -> bool:
        self.calls.append(("load_sram", len(blob)))
        return self.load_sram_ok

    def reset(self, *, hard: bool = True) -> None:
        self.calls.append(("reset", hard))

    def boot_to_playable(self, **kwargs) -> None:
        self.calls.append(("boot_to_playable", kwargs))

    def close(self) -> None:
        self.closed = True


class LoadSramTests(unittest.TestCase):
    def test_cli_observe_load_sram_false_refuses_and_true_writes_doc(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            rom_path = tmp / "cand.sfc"
            rom_path.write_bytes(b"fake-rom")
            hw_path = tmp / "hw.json"
            hw_path.write_text(json.dumps({"inputs": [["RIGHT", 2]]}))

            # Failing example: load_sram returns False -> TapeError raised, no reset, no output written.
            bad_sram = tmp / "bad.srm"
            bad_sram.write_bytes(b"\x00" * 16)
            out_fail = tmp / "fail.v2.json"
            rt_fail = _FakeObserveRuntime(load_sram_ok=False)
            args_fail = argparse.Namespace(
                rom=str(rom_path), sram=bad_sram, slot=1, hw_tape=hw_path,
                key="inputs", start_frame=0, route="obs_fail", out=out_fail,
            )
            with mock.patch.object(rtp, "open_runtime", return_value=rt_fail):
                with self.assertRaises(rtp.TapeError) as ctx:
                    rtp._cli_observe(args_fail)
            self.assertIn("load_sram", str(ctx.exception))
            self.assertIn("size=16", str(ctx.exception))
            self.assertEqual(rt_fail.calls, [("load_sram", 16)])
            self.assertTrue(rt_fail.closed)
            self.assertFalse(out_fail.exists())

            # Control: load_sram returns True -> observes and writes valid v2 tape doc.
            good_sram = tmp / "good.srm"
            good_sram.write_bytes(b"\x00" * 0x2000)
            out_ok = tmp / "ok.v2.json"
            rt_ok = _FakeObserveRuntime(load_sram_ok=True)
            game = FakeGame(door=99)
            args_ok = argparse.Namespace(
                rom=str(rom_path), sram=good_sram, slot=1, hw_tape=hw_path,
                key="inputs", start_frame=0, route="obs_ok", out=out_ok,
            )
            buf = io.StringIO()
            with mock.patch.object(rtp, "open_runtime", return_value=rt_ok):
                with mock.patch.object(rtp, "LakeSnesEmu", return_value=game):
                    with contextlib.redirect_stdout(buf):
                        rc = rtp._cli_observe(args_ok)
            self.assertEqual(rc, 0)
            self.assertEqual(rt_ok.calls, [("load_sram", 0x2000), ("reset", True)])
            self.assertTrue(rt_ok.closed)
            self.assertTrue(out_ok.exists())
            doc = rtp.load_doc(out_ok)
            self.assertEqual(doc["route"], "obs_ok")
            self.assertEqual(doc["rows"], 1)
            self.assertEqual(doc["steps"], [[RIGHT, 9, 0, 0x33, 2, 100]])

    def test_boot_start_load_sram_false_refuses_and_true_boots(self):
        rt_fail = _FakeObserveRuntime(load_sram_ok=False)
        with self.assertRaises(rtp.TapeError):
            rtp.boot_start(rt_fail, b"\x00" * 16, 1)
        self.assertEqual(rt_fail.calls, [("load_sram", 16)])

        rt_ok = _FakeObserveRuntime(load_sram_ok=True)
        rtp.boot_start(rt_ok, b"\x00" * 0x2000, 2)
        self.assertEqual(
            rt_ok.calls,
            [("load_sram", 0x2000), ("boot_to_playable", {"slot": 2, "use_cache": False, "seed_sram": False})],
        )


if __name__ == "__main__":
    unittest.main()
