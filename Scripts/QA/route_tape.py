#!/usr/bin/env python3
"""Route tape v2: drift-tolerant controller tapes for route_gate.

A v1 tape is one button set per *hardware* frame from a hard reset. Any change
in boot length, lag-frame count or transition length shifts every later input,
so v1 tapes only replay on the cartridge that earned them.

A v2 tape (schema ``oos.route-tape.v2``) instead:

* starts from a battery + slot booted by state (``boot_to_playable``: title ->
  file select -> spawn), then writes ``$7E0FA1 = 0`` and ``$7E001A = 0`` so the
  seed and frame counter start equal on every build (pair with an
  ``!ENABLE_RNG_PIN`` build so the seed never reads the H-counter);
* holds one controller input per *game* frame: a step sets the pad and runs
  hardware frames until the frame counter ``$1A`` ticks, so lag frames hold the
  same input instead of consuming the next one. With ``"pad_timing": "read"``
  (new tapes) a step also waits until the main loop is idle (``$12 = 0``), so the
  pad is latched for the next joypad read and every game frame reads the previous
  step's pad on any build; tapes without the field use the original ``tick``
  timing, whose pad-to-frame mapping depends on the build's lag frames (see
  PAD_TIMINGS);
* tags each step with a state key ``[module, indoors, loc, x, y]`` (``loc`` is
  the room when indoors, else the overworld area);
* collapses every transition (door, stairs, scroll, scene load, spotlight,
  ledge/water recovery) into one row: the step that starts it is kept, then the
  replayer feeds the recorded per-game-frame pads (``seq``, run-length; the last
  one is held if the transition runs longer, extras dropped if it ends sooner)
  until the game settles, and compares the post-transition key.
  Transitions may take a different number of game frames on another build;
  with ``rng_anchor`` the replayer then restores the recorded seed and frame
  counter so later random draws match again.

Rows (``steps``):
  play row        ``[mask, module, indoors, loc, x, y]``
  transition row  ``{"t": mask, "n": game_frames, "to": [module, indoors, loc, x, y],
                     "rng": [seed, frame_counter], "seq": [[mask, count], ...]}``
                  (``seq`` only when the pad changed during the transition; else ``t`` is held)
``mask`` is the SNES pad bitmask used by the LakeSnes shim (B=1, Y=2, SELECT=4,
START=8, UP=16, DOWN=32, LEFT=64, RIGHT=128, A=256, X=512, L=1024, R=2048).

Comparison: module, indoors and loc must match; x and y may differ by
``tolerance_px``. The replay reports the first out-of-tolerance row and keeps
playing; route_gate decides pass/fail from the semantic checkpoints, the final
battery fields and the cold reopen, exactly as for v1 routes.

CLI:
  route_tape.py observe  --rom R --sram S --hw-tape T [--start-frame F] --out tape.json
      convert a v1 hardware-frame run into a draft v2 tape by observing it
  route_tape.py replay   --rom R --tape tape.json [--no-rng-anchor] [--json out]
      a tape with an ``end`` block (end_state fields: key, hp, max_hp, keys, bigkey,
      rupees, room_flags) also fails (exit 1) unless the replay ends there
Both honour OOS_GAMEPLAY_SELECTION / OOS_GAMEPLAY_LANE (cartridge guard).
"""
from __future__ import annotations

import argparse
import ctypes as C
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

QA_DIR = Path(__file__).resolve().parent
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

SCHEMA = "oos.route-tape.v2"
PLAYABLE_MODULES = (0x07, 0x09, 0x0B)
INTERFACE_MODULE = 0x0E   # text boxes, item menu, save menu: input matters
GAME_OVER_MODULE = 0x12
END_MODULES = (0x00, 0x01)  # title / file select after Save and Quit
DEFAULT_TOL_PX = 4
MAX_LAG_FRAMES = 600       # hardware frames one game frame may take (D6 mines entry pauses $1A for 95)
TRANSITION_SLACK = 600     # game frames a transition may run past its recorded length
TRANSITION_START_WINDOW = 60  # game frames the replay waits for a recorded transition to begin

A_MODULE, A_SUB, A_BRIGHT, A_FRAME = 0x7E0010, 0x7E0011, 0x7E0013, 0x7E001A
A_INDOORS, A_Y, A_X, A_AREA, A_ROOM, A_SEED = 0x7E001B, 0x7E0020, 0x7E0022, 0x7E008A, 0x7E00A0, 0x7E0FA1
A_ROOM_FLAGS = 0x7EF000
A_NMI_FLAG = 0x7E0012  # 0 = main loop idle (next NMI reads the pads, then INC $1A); 1 = frame still running

# Pad timing. The NMI reads the joypad only when $12 = 0 and the main loop increments
# $1A right after; in LakeSnes the pad it reads is the one held through the previous
# hardware frame. ``tick`` steps (the original v2 engine) return as soon as $1A ticks,
# so the next pad is set before the frame finishes: without lag the game reads the
# previous step's pad, after a lag frame it reads the current one and the previous
# step's pad is never read. Which pad a game frame gets then depends on the build's
# lag frames, and a tape recorded on one build desyncs on a build with fewer lag
# frames. ``read`` steps run until $1A has ticked AND the main loop is idle ($12 = 0):
# each step's pad is latched for the next read, so game frame k+1 always reads step
# k's pad and the observed key is the finished frame, whatever the lag. Tapes carry
# ``pad_timing``; tapes without it are ``tick`` (d6_clear_v2).
PAD_TICK, PAD_READ = "tick", "read"
PAD_TIMINGS = (PAD_TICK, PAD_READ)
END_FIELDS = {  # name: (WRAM address, width) read for the replay end state
    "hp": (0x7EF36D, 1), "max_hp": (0x7EF36C, 1), "keys": (0x7EF36F, 1),
    "bigkey": (0x7EF366, 2), "rupees": (0x7EF360, 2),
}

BUTTONS = ("B", "Y", "SELECT", "START", "UP", "DOWN", "LEFT", "RIGHT", "A", "X", "L", "R")


class TapeError(ValueError):
    pass


class Stall(RuntimeError):
    """The frame counter did not tick within MAX_LAG_FRAMES hardware frames."""


class TransitionTimeout(RuntimeError):
    pass


# --------------------------------------------------------------------------------------
# Pure logic


def mask_of(buttons: str | int | None) -> int:
    if isinstance(buttons, int):
        return buttons & 0xFFF
    mask = 0
    for tok in str(buttons or "").replace("+", " ").replace(",", " ").split():
        tok = tok.upper()
        if tok not in BUTTONS:
            raise TapeError(f"unknown button {tok!r}")
        mask |= 1 << BUTTONS.index(tok)
    return mask


def buttons_of(mask: int) -> str:
    return "+".join(b for i, b in enumerate(BUTTONS) if mask >> i & 1)


def hw_inputs(runs: list[Any]) -> list[int]:
    """Expand a v1 run-length input list into one pad mask per hardware frame.

    Accepts ``[buttons, count]`` (route_gate inputs) and ``[count, buttons]`` (pilot
    ``actions``, e.g. proof_tape.json) pairs; the count is the int member."""
    out: list[int] = []
    for i, pair in enumerate(runs):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise TapeError(f"inputs[{i}]: expected a [buttons, count] pair, got {pair!r}")
        a, b = pair
        if isinstance(a, int) and not isinstance(b, int):
            a, b = b, a
        if not isinstance(b, int) or b < 0:
            raise TapeError(f"inputs[{i}]: count must be a non-negative int, got {pair!r}")
        out.extend([mask_of(a)] * b)
    return out


def phase(module: int, sub: int, bright: int) -> str:
    """'play' (input drives the game), 'transition' (hold and wait) or 'end' (title/file select)."""
    if module in END_MODULES:
        return "end"
    if module in PLAYABLE_MODULES and sub == 0 and bright == 0x0F:
        return "play"
    if module in (INTERFACE_MODULE, GAME_OVER_MODULE):
        return "play"
    return "transition"


@dataclass(frozen=True)
class Key:
    module: int
    indoors: int
    loc: int
    x: int
    y: int

    def as_list(self) -> list[int]:
        return [self.module, self.indoors, self.loc, self.x, self.y]

    @classmethod
    def of(cls, values: Iterable[int]) -> "Key":
        v = [int(x) for x in values]
        if len(v) != 5:
            raise TapeError(f"state key needs 5 values, got {v}")
        return cls(*v)


def compare_key(expected: Key, observed: Key, tol: int) -> dict[str, list[int]] | None:
    """None when the observed key is inside tolerance; else {field: [expected, observed]}."""
    diff = {}
    for name in ("module", "indoors", "loc"):
        if getattr(expected, name) != getattr(observed, name):
            diff[name] = [getattr(expected, name), getattr(observed, name)]
    for name in ("x", "y"):
        if abs(getattr(expected, name) - getattr(observed, name)) > tol:
            diff[name] = [getattr(expected, name), getattr(observed, name)]
    return diff or None


def play_row(mask: int, key: Key) -> list[int]:
    return [mask, *key.as_list()]


def transition_row(mask: int, n: int, key: Key, seed: int, counter: int,
                   seq: list[int] | None = None) -> dict[str, Any]:
    row = {"t": mask, "n": n, "to": key.as_list(), "rng": [seed, counter]}
    if seq and any(m != mask for m in seq):
        row["seq"] = rle(seq)
    return row


def rle(masks: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for m in masks:
        if out and out[-1][0] == m:
            out[-1][1] += 1
        else:
            out.append([m, 1])
    return out


def unrle(runs: list[list[int]]) -> list[int]:
    return [int(m) for m, n in runs for _ in range(int(n))]


def transition_masks(row: dict[str, Any]) -> list[int]:
    """Per-game-frame pads for a transition row; the replay holds the last one past the end."""
    return unrle(row["seq"]) if row.get("seq") else [int(row["t"])]


def is_transition(row: Any) -> bool:
    return isinstance(row, dict)


def row_key(row: Any) -> Key:
    return Key.of(row["to"]) if is_transition(row) else Key.of(row[1:])


def row_mask(row: Any) -> int:
    return int(row["t"]) if is_transition(row) else int(row[0])


def validate_steps(steps: list[Any]) -> None:
    for i, row in enumerate(steps):
        if is_transition(row):
            if not {"t", "n", "to"} <= set(row) or int(row["n"]) < 1:
                raise TapeError(f"steps[{i}]: transition rows need t, n>=1 and to")
            Key.of(row["to"])
            if "rng" in row and len(row["rng"]) != 2:
                raise TapeError(f"steps[{i}]: rng must be [seed, frame_counter]")
            if "seq" in row and (not row["seq"] or any(len(r) != 2 or int(r[1]) < 1 for r in row["seq"])):
                raise TapeError(f"steps[{i}]: seq must be [[mask, count>=1], ...]")
        elif not isinstance(row, list) or len(row) != 6:
            raise TapeError(f"steps[{i}]: play rows are [mask, module, indoors, loc, x, y]")


def end_state(emu: Any) -> dict[str, Any]:
    """Where the replay ended: state key plus the battery fields a smoke compares."""
    r8, r16 = emu.r8, emu.r16
    indoors = r8(A_INDOORS)
    loc = r16(A_ROOM) if indoors else r8(A_AREA)
    out: dict[str, Any] = dict(key=[r8(A_MODULE), indoors, loc, r16(A_X), r16(A_Y)])
    for name, (addr, width) in END_FIELDS.items():
        out[name] = r16(addr) if width == 2 else r8(addr)
    # door/chest/key-block flags of the current room ($7EF000 + 2*room, low nibble is quadrants)
    out["room_flags"] = r16(A_ROOM_FLAGS + 2 * (loc & 0x1FF)) & 0xFFF0 if indoors else None
    return out


def compare_end(expected: dict[str, Any], observed: dict[str, Any], tol: int) -> dict[str, list[Any]] | None:
    """None when every expected field matches (x/y within `tol`); else {field: [expected, observed]}."""
    diff: dict[str, list[Any]] = {}
    for name, want in expected.items():
        got = observed.get(name)
        if name == "key":
            kd = compare_key(Key.of(want), Key.of(got), tol)
            if kd:
                diff["key"] = [want, got]
        elif want != got:
            diff[name] = [want, got]
    return diff or None


def game_frames(steps: list[Any]) -> int:
    return sum(int(r["n"]) if is_transition(r) else 1 for r in steps)


def steps_from_observations(frames: Iterable[dict[str, int]]) -> list[Any]:
    """Collapse a per-hardware-frame observation stream into v2 rows (observe mode).

    Each frame dict holds the pad ``mask`` held during that hardware frame and the
    state read after it: frame (counter), module, sub, bright, indoors, loc, x, y, seed.
    A game frame happens when the counter changes; lag frames are dropped. The
    game frame that enters a transition is a play row; the following game frames
    up to and including the first settled one become one transition row with the
    pads seen on them.
    """
    rows: list[Any] = []
    last = None
    hold = n = 0
    seq: list[int] = []
    in_transition = False
    for f in frames:
        if last is not None and f["frame"] == last:
            continue  # lag frame
        if last is None:
            last = f["frame"]
            continue  # first observation only anchors the counter
        last = f["frame"]
        key = Key(f["module"], f["indoors"], f["loc"], f["x"], f["y"])
        p = phase(f["module"], f["sub"], f["bright"])
        if in_transition:
            n += 1
            seq.append(f["mask"])
            if p != "transition":
                rows.append(transition_row(seq[0], n, key, f["seed"], f["frame"], seq))
                in_transition = False
            continue
        rows.append(play_row(f["mask"], key))
        if p == "transition":
            in_transition, n, seq = True, 0, []
    return rows


class CheckpointMarker:
    """Assign each ordered checkpoint the first step where its expectation holds."""

    def __init__(self, checkpoints: list[dict[str, Any]], match: Callable[[dict[str, Any], Callable], bool]):
        self.pending = list(checkpoints)
        self.match = match
        self.marked: list[dict[str, Any]] = []

    def observe(self, step: int, read: Callable[[str], int]) -> None:
        while self.pending and self.match(self.pending[0]["expect"], read):
            cp = self.pending.pop(0)
            self.marked.append(dict(cp, frame=step))


# --------------------------------------------------------------------------------------
# Emulator adapter and engine


class LakeSnesEmu:
    """Thin fast adapter over lakesnes_gauntlet.LakeSnesRuntime (direct WRAM reads)."""

    def __init__(self, rt: Any):
        import lakesnes_gauntlet as lg

        self.rt, self.lib, self.ctx = rt, rt.lib, rt._check_open()
        self.stats = lg.GauntletFrameStats()
        self._bind()

    def _bind(self) -> None:
        ptr = self.lib.gauntlet_wram_ptr(self.ctx)
        self.wram = (C.c_uint8 * 0x20000).from_address(C.addressof(ptr.contents))

    def r8(self, addr: int) -> int:
        return self.wram[((addr >> 16) & 1) << 16 | (addr & 0xFFFF)]

    def r16(self, addr: int) -> int:
        return self.r8(addr) | self.r8(addr + 1) << 8

    def w8(self, addr: int, value: int) -> None:
        self.rt.w8(addr, value)

    def set_mask(self, mask: int) -> None:
        self.lib.gauntlet_set_buttons_mask(self.ctx, 1, mask)

    def frame(self) -> None:
        self.lib.gauntlet_run_frame(self.ctx, C.byref(self.stats))

    def save(self) -> bytes:
        return self.rt.save_state()

    def load(self, blob: bytes) -> None:
        savestate_guard.require_matching_savestate_bytes(blob, rom_sha256=self.rt.rom_sha256)
        self.rt.load_state(blob)
        self._bind()


class Engine:
    """Game-frame stepping with transition collapse. Records rows as it plays.

    ``pad_timing`` says when a step's pad reaches the game (see PAD_TIMINGS):
    ``tick`` (legacy) returns as soon as ``$1A`` ticks; ``read`` returns once the
    main loop is idle again, so every step's pad is the one the next NMI reads."""

    def __init__(self, emu: Any, *, max_lag: int = MAX_LAG_FRAMES, pad_timing: str = PAD_TICK):
        if pad_timing not in PAD_TIMINGS:
            raise TapeError(f"pad_timing must be one of {PAD_TIMINGS}, got {pad_timing!r}")
        self.emu = emu
        self.max_lag = max_lag
        self.pad_timing = pad_timing
        self.rows: list[Any] = []
        self.hw_frames = 0
        self.lag_frames = 0

    def key(self) -> Key:
        r8 = self.emu.r8
        indoors = r8(A_INDOORS)
        loc = self.emu.r16(A_ROOM) if indoors else r8(A_AREA)
        return Key(r8(A_MODULE), indoors, loc, self.emu.r16(A_X), self.emu.r16(A_Y))

    def phase(self) -> str:
        r8 = self.emu.r8
        return phase(r8(A_MODULE), r8(A_SUB), r8(A_BRIGHT))

    def tick(self, mask: int) -> None:
        """One game frame: hold `mask` until the frame counter changes (``read``: and the
        main loop is idle again, so `mask` is latched for the next joypad read)."""
        emu = self.emu
        before = emu.r8(A_FRAME)
        emu.set_mask(mask)
        ticked = False
        for i in range(self.max_lag):
            emu.frame()
            self.hw_frames += 1
            ticked = ticked or emu.r8(A_FRAME) != before
            if ticked and (self.pad_timing == PAD_TICK or emu.r8(A_NMI_FLAG) == 0):
                self.lag_frames += i
                return
        raise Stall(f"frame counter stuck at {before} for {self.max_lag} hardware frames")

    def step(self, mask: int) -> Key:
        self.tick(mask)
        key = self.key()
        self.rows.append(play_row(mask, key))
        return key

    def transition(self, mask: int, *, limit: int, seq: list[int] | None = None) -> tuple[Key, int]:
        """Feed `seq` (else hold `mask`) until the game leaves the transition; record one row."""
        pads = seq or [mask]
        used: list[int] = []
        n = 0
        while True:
            pad = pads[n] if n < len(pads) else pads[-1]
            used.append(pad)
            self.tick(pad)
            n += 1
            if self.phase() != "transition":
                break
            if n >= limit:
                raise TransitionTimeout(f"transition still running after {n} game frames")
        key = self.key()
        self.rows.append(transition_row(used[0], n, key, self.emu.r8(A_SEED), self.emu.r8(A_FRAME), used))
        return key, n

    def drive(self, mask: int, *, hold: int | None = None, limit: int = 4000) -> Key:
        """Recorder step for any input source: play one game frame; run any transition it starts."""
        key = self.step(mask)
        if self.phase() == "transition":
            key, _ = self.transition(mask if hold is None else hold, limit=limit)
        return key

    def mark(self) -> tuple[bytes, int, int, int]:
        return self.emu.save(), len(self.rows), self.hw_frames, self.lag_frames

    def restore(self, mark: tuple[bytes, int, int, int]) -> None:
        blob, n, hw, lag = mark
        self.emu.load(blob)
        del self.rows[n:]
        self.hw_frames, self.lag_frames = hw, lag


def start_anchor(emu: Any) -> None:
    emu.w8(A_SEED, 0)
    emu.w8(A_FRAME, 0)


def replay_steps(engine: Engine, steps: list[Any], *, tol: int = DEFAULT_TOL_PX, rng_anchor: bool = True,
                 on_row: Callable[[int], None] | None = None, stop_on_end: bool = True) -> dict[str, Any]:
    """Play v2 rows; compare keys; never stops on a key mismatch (semantic checks decide)."""
    first = None
    mismatches = 0
    anchors = dict(applied=0, changed=0)
    transitions = dict(count=0, length_delta=0, max_abs_delta=0, not_started=0)
    status, error = "complete", None
    i = -1
    try:
        for i, row in enumerate(steps):
            mask = row_mask(row)
            if is_transition(row):
                transitions["count"] += 1
                if engine.phase() != "transition":
                    for _ in range(TRANSITION_START_WINDOW):
                        engine.tick(mask)
                        if engine.phase() == "transition":
                            break
                if engine.phase() == "transition":
                    obs, n = engine.transition(mask, limit=int(row["n"]) + TRANSITION_SLACK,
                                               seq=transition_masks(row))
                    delta = n - int(row["n"])
                    transitions["length_delta"] += delta
                    transitions["max_abs_delta"] = max(transitions["max_abs_delta"], abs(delta))
                else:
                    transitions["not_started"] += 1
                    obs = engine.key()
                if rng_anchor and row.get("rng") and engine.phase() == "play":
                    seed, counter = (int(v) for v in row["rng"])
                    anchors["applied"] += 1
                    if (engine.emu.r8(A_SEED), engine.emu.r8(A_FRAME)) != (seed, counter):
                        anchors["changed"] += 1
                        engine.emu.w8(A_SEED, seed)
                        engine.emu.w8(A_FRAME, counter)
            else:
                obs = engine.step(mask)
            diff = compare_key(row_key(row), obs, tol)
            if diff:
                mismatches += 1
                if first is None:
                    first = dict(step=i, kind="transition" if is_transition(row) else "play",
                                 expected=row_key(row).as_list(), observed=obs.as_list(), diff=diff)
            if on_row is not None:
                on_row(i + 1)
            if stop_on_end and engine.phase() == "end" and i + 1 < len(steps) and \
                    all(is_transition(r) or phase(r[1], 0, 0x0F) == "end" for r in steps[i + 1:]):
                break
    except (Stall, TransitionTimeout) as exc:
        status, error = "stalled", f"step {i}: {exc}"
    return dict(status=status, error=error, rows_played=i + 1, rows=len(steps), first_divergence=first,
                mismatched_rows=mismatches, rng_anchor=dict(enabled=rng_anchor, **anchors),
                transitions=transitions, hw_frames=engine.hw_frames, lag_frames=engine.lag_frames)


# --------------------------------------------------------------------------------------
# Tape documents


def sha256_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def make_doc(*, route: str, rom_sha256: str, start: dict[str, Any], steps: list[Any],
             checkpoints: list[dict[str, Any]] | None = None, tol: int = DEFAULT_TOL_PX,
             provenance: dict[str, Any] | None = None, end: dict[str, Any] | None = None,
             pad_timing: str = PAD_TICK) -> dict[str, Any]:
    """``end`` (optional): the end_state() fields ``replay`` must reproduce (smoke tapes).
    ``pad_timing``: the Engine timing the rows were recorded with (stored unless ``tick``)."""
    validate_steps(steps)
    if pad_timing not in PAD_TIMINGS:
        raise TapeError(f"pad_timing must be one of {PAD_TIMINGS}, got {pad_timing!r}")
    doc = dict(schema=SCHEMA, route=route, recorded_on=rom_sha256, start=start, tolerance_px=tol,
               rows=len(steps), game_frames=game_frames(steps), checkpoints=checkpoints or [],
               provenance=provenance or {})
    if pad_timing != PAD_TICK:
        doc["pad_timing"] = pad_timing
    if end:
        doc["end"] = end
    doc["steps"] = steps
    return doc


def dump_doc(doc: dict[str, Any]) -> str:
    """One row per line: diffable, still compact."""
    head = {k: v for k, v in doc.items() if k != "steps"}
    body = ",\n".join(json.dumps(r, separators=(",", ":")) for r in doc["steps"])
    text = json.dumps(head, indent=1)[:-2]
    return text + ',\n "steps": [\n' + body + "\n ]\n}\n"


def load_doc(path: Path, sha256: str | None = None) -> dict[str, Any]:
    blob = Path(path).read_bytes()
    if sha256 and sha256_bytes(blob) != sha256:
        raise TapeError(f"tape {path} sha256 {sha256_bytes(blob)} != {sha256}")
    doc = json.loads(blob)
    if doc.get("schema") != SCHEMA:
        raise TapeError(f"tape {path}: schema must be {SCHEMA}")
    pad_timing_of(doc)
    validate_steps(doc["steps"])
    return doc


def pad_timing_of(doc: dict[str, Any]) -> str:
    """The Engine pad timing a tape was recorded with (tapes before ``pad_timing``: tick)."""
    timing = doc.get("pad_timing", PAD_TICK)
    if timing not in PAD_TIMINGS:
        raise TapeError(f"tape pad_timing must be one of {PAD_TIMINGS}, got {timing!r}")
    return timing


# --------------------------------------------------------------------------------------
# Emulator entry points


def open_runtime(rom_bytes: bytes) -> Any:
    import lakesnes_gauntlet as lg

    return lg.LakeSnesRuntime(rom_bytes)


def boot_start(rt: Any, sram: bytes, slot: int) -> None:
    if not rt.load_sram(sram):
        raise TapeError("emulator rejected start battery")
    rt.boot_to_playable(slot=slot, use_cache=False, seed_sram=False)


def observe_hw_tape(rt: Any, hw_inputs: list[int], start_frame: int) -> list[dict[str, int]]:
    """Play a v1 per-hardware-frame input list from `start_frame` and observe each frame."""
    emu = LakeSnesEmu(rt)
    r8, r16 = emu.r8, emu.r16
    out = []
    for f in range(start_frame, len(hw_inputs)):
        emu.set_mask(hw_inputs[f])
        emu.frame()
        indoors = r8(A_INDOORS)
        out.append(dict(mask=hw_inputs[f], frame=r8(A_FRAME), module=r8(A_MODULE), sub=r8(A_SUB),
                        bright=r8(A_BRIGHT), indoors=indoors, loc=r16(A_ROOM) if indoors else r8(A_AREA),
                        x=r16(A_X), y=r16(A_Y), seed=r8(A_SEED), hw=f))
    return out


def _cli_replay(args: argparse.Namespace) -> int:
    doc = load_doc(args.tape)
    start = doc["start"]
    rt = open_runtime(Path(args.rom).read_bytes())
    try:
        boot_start(rt, Path(os.path.expandvars(start["sram_path"])).read_bytes(), int(start["slot"]))
        emu = LakeSnesEmu(rt)
        start_anchor(emu)
        engine = Engine(emu, pad_timing=pad_timing_of(doc))
        t0 = time.monotonic()
        res = replay_steps(engine, doc["steps"], tol=args.tol if args.tol is not None else doc["tolerance_px"],
                           rng_anchor=not args.no_rng_anchor)
        res["wall_seconds"] = round(time.monotonic() - t0, 1)
        res["end_key"] = engine.key().as_list()
        res["end_state"] = end_state(emu)
        res["sram_sha256"] = sha256_bytes(rt.read_sram())
    finally:
        rt.close()
    tol = args.tol if args.tol is not None else doc["tolerance_px"]
    res["end_diff"] = compare_end(doc["end"], res["end_state"], tol) if doc.get("end") else None
    res["end_match"] = None if not doc.get("end") else res["end_diff"] is None
    text = json.dumps(res, indent=1)
    if args.json:
        Path(args.json).write_text(text + "\n")
    print(text)
    return 0 if res["status"] == "complete" and res["end_match"] is not False else 1


def _cli_observe(args: argparse.Namespace) -> int:
    raw = json.loads(Path(args.hw_tape).read_text())
    for part in args.key.split("."):
        raw = raw[part]
    hw = hw_inputs(raw)
    sram = Path(args.sram).read_bytes()
    rt = open_runtime(Path(args.rom).read_bytes())
    try:
        if not rt.load_sram(sram):
            raise TapeError(
                f"emulator rejected observe battery {args.sram} "
                f"(load_sram returned False, size={len(sram)})"
            )
        rt.reset(hard=True)
        emu = LakeSnesEmu(rt)
        for f in range(args.start_frame):
            emu.set_mask(hw[f])
            emu.frame()
        steps = steps_from_observations(observe_hw_tape(rt, hw, args.start_frame))
        rom_sha = rt.rom_sha256
    finally:
        rt.close()
    doc = make_doc(route=args.route, rom_sha256=rom_sha,
                   start=dict(sram_path=str(args.sram), slot=args.slot, note="observe mode draft"),
                   steps=steps, provenance=dict(source=str(args.hw_tape), start_frame=args.start_frame,
                                                mode="observe"))
    Path(args.out).write_text(dump_doc(doc))
    print(json.dumps({k: doc[k] for k in ("rows", "game_frames")}))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("replay", help="replay a v2 tape and report the first out-of-tolerance step")
    rp.add_argument("--rom", required=True)
    rp.add_argument("--tape", type=Path, required=True)
    rp.add_argument("--tol", type=int, default=None)
    rp.add_argument("--no-rng-anchor", action="store_true")
    rp.add_argument("--json", default=None)
    ob = sub.add_parser("observe", help="draft a v2 tape by observing a v1 hardware-frame run")
    ob.add_argument("--rom", required=True)
    ob.add_argument("--sram", type=Path, required=True)
    ob.add_argument("--slot", type=int, default=1)
    ob.add_argument("--hw-tape", type=Path, required=True)
    ob.add_argument("--key", default="inputs")
    ob.add_argument("--start-frame", type=int, default=0)
    ob.add_argument("--route", default="route")
    ob.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    return _cli_replay(args) if args.cmd == "replay" else _cli_observe(args)


if __name__ == "__main__":
    sys.exit(main())
