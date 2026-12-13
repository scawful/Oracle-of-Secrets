#!/usr/bin/env python3
"""Replay every earned controller route against a candidate ROM and gate on meaning and lag.

An earned route is a frame-exact controller tape that starts from a portable
battery (8 KiB SRAM), hard-resets the console, and plays to a dungeon clear or a
game-written save. ``Tests/baselines/route_gate/routes.json`` lists each route,
its AFS tape/battery and the checkpoints that define success.

Pass/fail is semantic:
  * each checkpoint must be reached inside its frame window with the expected
    location (room/area/module) and progression fields (items, flags, keys);
  * the final battery must hold the expected SRAM fields for the played slot;
  * an optional cold reopen boots that battery in a fresh console.
SRAM and checkpoint hash equality are reported as info only.

Segments (default mode): each route is split at its ``resume_points``. A resume
point is a game-written battery recorded on the earned cartridge (scripted Save
and Quit branched at a checkpoint or dungeon arrival, ``--plan-segments``) and is
kept only if a cold boot of it (title -> file select -> spawn) puts Link where the
tape stands at that frame. Each later segment cold-boots the candidate from that
battery, checks the spawn, and plays only its slice of the tape, so drift resets
at every resume point and a failure names one segment. Oracle respawns every
Save and Quit in Link's house (plus special cases such as the Kalyxo prison
cell), so most dungeon checkpoints cannot be resume points; those stretches stay
long segments. ``--full`` replays the whole tape uninterrupted (and is the mode
that writes lag baselines).

Tape v2 (``--format v2``; routes with ``"format": "v2"``): the tape is a
``Scripts/QA/route_tape.py`` document (one input per game frame, state-keyed
rows, transitions run to completion) that starts from the route battery booted
by state with the seed and frame counter zeroed. Checkpoint ``frame`` values
count tape rows. v2 routes need an ``!ENABLE_RNG_PIN`` build; they are skipped
unless ``--format v2`` or ``all`` is given, and they have no lag baseline (the
report lists hardware/lag frames, transition length drift, RNG anchors and the
first out-of-tolerance row as info).

Lag: every emulated frame is attributed to a location key (``room:$XXX``,
``area:$XX`` or ``boot``) and counted as lag when the game-frame counter $1A did
not advance (the same delta math as ``cpu_profiler.CpuProfiler.record_sample``).
Per-location p50/p99/max of 60-frame window lag plus totals are stored in
``Tests/baselines/route_gate/lag_<route>.json``. A location regresses when a
metric exceeds its baseline by both the relative (+25%) and absolute (+2 frames)
thresholds. Locations reached after the route diverged from the baseline
location sequence are reported but never fail the lag gate.

Runtime (LakeSnes in-process, one core each, measured on a loaded M-series host
2026-12-05): D6 ~1.5-2 min, D2 ~3-4 min, D4 ~5 min, D3 ferry ~6.5-7.5 min.
``--jobs 3`` runs the three default routes in ~7.5 min wall.

The LakeSnes runtime enforces the project's gameplay-cartridge guard
(Scripts/Agents/gameplay_cartridge.py). A candidate that is not the selected
cartridge or a recorded lane is reported as ``refused`` (exit 2); register the
candidate as a lane or set ``OOS_GAMEPLAY_SELECTION``/``OOS_GAMEPLAY_LANE``.

Exit codes: 0 all routes pass; 1 a route failed or regressed lag; 2 a route
could not run (missing input, hash mismatch, guard refusal, emulator error).
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import ctypes as C
import hashlib
import json
import os
import sys
from pathlib import Path

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

QA_DIR = Path(__file__).resolve().parent
REPO_ROOT = QA_DIR.parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

from cpu_profiler import CpuProfiler, _percentile  # noqa: E402

DEFAULT_REGISTRY = REPO_ROOT / "Tests" / "baselines" / "route_gate" / "routes.json"
REGISTRY_SCHEMA = "oos.route-gate.v1"
TAPE_FORMATS = ("v1", "v2")
BASELINE_SCHEMA = "oos.route-gate.lag.v1"
DEFAULT_TOLERANCE = 120          # checkpoint frame window half-width
DEFAULT_LAG_PCT = 0.25
DEFAULT_LAG_ABS = 2
DEFAULT_DIVERGENCE_FRAMES = 120  # location change this far off the baseline = divergence
LAG_WINDOW = 60                  # frames per lag sample window
LAG_METRICS = ("lag_frames", "p99", "max")
GAME_OVER_MODULE = 0x12
BOOT_MODULES = frozenset(range(0x00, 0x06)) | {0x14}

PATH_VARS = {
    "AFS": ("ROUTE_GATE_AFS", Path.home() / ".context/projects/oracle-of-secrets/scratchpad/handoffs"),
    "SCRATCH": ("ROUTE_GATE_SCRATCH", Path.home() / "src/hobby/oracle-of-secrets-scratch"),
    "REPO": ("ROUTE_GATE_REPO", REPO_ROOT),
}

# name -> (WRAM address, byte width). $7EF000-$7EF4FF also map into the save slot.
FIELDS: dict[str, tuple[int, int]] = {
    "module": (0x7E0010, 1),
    "submodule": (0x7E0011, 1),
    "brightness": (0x7E0013, 1),
    "frame_counter": (0x7E001A, 1),
    "indoors": (0x7E001B, 1),
    "y": (0x7E0020, 2),
    "x": (0x7E0022, 2),
    "link_state": (0x7E005D, 1),
    "area": (0x7E008A, 1),
    "room": (0x7E00A0, 2),
    "goron_switch": (0x7EF1AE, 2),
    "escape": (0x7EF306, 1),
    "harbor": (0x7EF307, 1),
    "bow": (0x7EF340, 1),
    "hookshot": (0x7EF342, 1),
    "bombs": (0x7EF343, 1),
    "mushroom": (0x7EF344, 1),
    "hammer": (0x7EF34B, 1),
    "flute": (0x7EF34C, 1),
    "book": (0x7EF34E, 1),
    "boots": (0x7EF355, 1),
    "sword": (0x7EF359, 1),
    "shield": (0x7EF35A, 1),
    "rupees": (0x7EF360, 2),
    "compass": (0x7EF364, 2),
    "bigkey": (0x7EF366, 2),
    "map": (0x7EF368, 2),
    "max_hp": (0x7EF36C, 1),
    "hp": (0x7EF36D, 1),
    "keys": (0x7EF36F, 1),
    "pendants": (0x7EF374, 1),
    "arrows": (0x7EF377, 1),
    "essences": (0x7EF37A, 1),
    "bombchu": (0x7EF3B0, 1),
    "songs": (0x7EF3B1, 1),
    "bow_flags": (0x7EF3C3, 1),
    "follower": (0x7EF3CC, 1),
    "curse": (0x7EF456, 1),
    "mask": (0x7EF466, 1),
}
SAVE_WRAM_BASE = 0x7EF000
SAVE_SLOT_SIZE = 0x500
TRACE_FIELDS = ("module", "submodule", "indoors", "room", "area", "x", "y", "hp", "max_hp",
                "keys", "essences", "bigkey", "compass", "sword")


class RegistryError(ValueError):
    pass


class RouteRefused(RuntimeError):
    """Inputs or the cartridge guard prevented the route from running."""


# --------------------------------------------------------------------------------------
# Registry


def expand_path(text: str) -> Path:
    out = text
    for name, (env, default) in PATH_VARS.items():
        out = out.replace("${" + name + "}", os.environ.get(env, str(default)))
    return Path(out).expanduser()


def parse_int(value: Any) -> int:
    if isinstance(value, bool):
        raise RegistryError(f"boolean is not a number: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip().lower().replace("$", "0x")
        return int(text, 0)
    raise RegistryError(f"not a number: {value!r}")


def normalize_spec(spec: Any) -> dict[str, Any]:
    """Turn a checkpoint expectation into {'op': ..., ...} with ints."""
    if isinstance(spec, (int, str)) and not isinstance(spec, bool):
        return {"eq": parse_int(spec)}
    if isinstance(spec, list):
        return {"in": [parse_int(v) for v in spec]}
    if isinstance(spec, dict):
        allowed = {"eq", "ne", "min", "max", "in", "mask", "value"}
        extra = set(spec) - allowed
        if extra or not spec:
            raise RegistryError(f"unknown expectation keys {sorted(extra)} in {spec!r}")
        out: dict[str, Any] = {}
        for key, val in spec.items():
            out[key] = [parse_int(v) for v in val] if key == "in" else parse_int(val)
        if "value" in out and "mask" not in out:
            raise RegistryError(f"'value' requires 'mask' in {spec!r}")
        return out
    raise RegistryError(f"unsupported expectation {spec!r}")


def spec_matches(value: int, spec: dict[str, Any]) -> bool:
    if "eq" in spec and value != spec["eq"]:
        return False
    if "ne" in spec and value == spec["ne"]:
        return False
    if "min" in spec and value < spec["min"]:
        return False
    if "max" in spec and value > spec["max"]:
        return False
    if "in" in spec and value not in spec["in"]:
        return False
    if "mask" in spec:
        want = spec.get("value", spec["mask"])
        if value & spec["mask"] != want:
            return False
    return True


def parse_expect(raw: dict[str, Any], where: str, *, save_fields: bool = False) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict):
        raise RegistryError(f"{where}: expect must be an object")
    out = {}
    for name, spec in raw.items():
        if name not in FIELDS:
            raise RegistryError(f"{where}: unknown field {name!r}")
        if save_fields and not SAVE_WRAM_BASE <= FIELDS[name][0] < SAVE_WRAM_BASE + SAVE_SLOT_SIZE:
            raise RegistryError(f"{where}: field {name!r} is not stored in the save slot")
        try:
            out[name] = normalize_spec(spec)
        except (RegistryError, ValueError) as error:
            raise RegistryError(f"{where}.{name}: {error}") from error
    return out


@dataclass
class Checkpoint:
    name: str
    frame: int
    tolerance: int
    expect: dict[str, dict[str, Any]]
    note: str = ""

    @property
    def lo(self) -> int:
        return max(0, self.frame - self.tolerance)

    @property
    def hi(self) -> int:
        return self.frame + self.tolerance


@dataclass
class Route:
    id: str
    title: str
    tape_path: Path
    tape_key: str
    tape_order: str
    tape_sha256: str | None
    frames: int
    seed_path: Path
    seed_sha256: str | None
    checkpoints: list[Checkpoint]
    earned_rom: Path | None = None
    earned_rom_sha256: str | None = None
    earned_guard_env: dict[str, str] = field(default_factory=dict)
    final_slot: int | None = None
    final_expect: dict[str, dict[str, Any]] = field(default_factory=dict)
    final_sram_sha256: str | None = None
    reopen_slot: int | None = None
    reopen_expect: dict[str, dict[str, Any]] = field(default_factory=dict)
    expected_runtime_s: float | None = None
    optional: bool = False
    evidence: str = ""
    slot: int = 1
    resume_points: list["ResumePoint"] = field(default_factory=list)
    format: str = "v1"
    tolerance_px: int | None = None
    rng_anchor: bool = True


@dataclass
class ResumePoint:
    """A game-written battery recorded on the earned cartridge at tape frame `frame`.

    Cold-booting that battery (title -> file select -> spawn) must put Link where
    the tape is at `frame`; `spawn` lists the fields checked after the boot."""
    name: str
    frame: int
    sram_path: Path
    sram_sha256: str | None
    spawn: dict[str, dict[str, Any]]
    note: str = ""


@dataclass
class Segment:
    index: int
    name: str
    start: int
    end: int
    resume: ResumePoint | None
    checkpoints: list[Checkpoint]
    last: bool


def _require(obj: dict[str, Any], key: str, where: str) -> Any:
    if key not in obj:
        raise RegistryError(f"{where}: missing {key!r}")
    return obj[key]


def parse_route(raw: dict[str, Any], defaults: dict[str, Any]) -> Route:
    rid = _require(raw, "id", "route")
    where = f"route {rid}"
    tape = _require(raw, "tape", where)
    seed = _require(raw, "seed_sram", where)
    fmt = raw.get("format", "v1")
    if fmt not in TAPE_FORMATS:
        raise RegistryError(f"{where}: format must be one of {TAPE_FORMATS}")
    if fmt == "v2":
        if raw.get("resume_points"):
            raise RegistryError(f"{where}: v2 routes start from a booted battery; resume_points are v1 only")
        tape = dict(tape, key="steps", frames=_require(tape, "rows", f"{where}.tape"))
    order = tape.get("order", "button_frames")
    if order not in ("button_frames", "frames_button"):
        raise RegistryError(f"{where}: tape.order must be button_frames or frames_button")
    frames = parse_int(_require(tape, "frames", f"{where}.tape"))
    tol_default = parse_int(raw.get("tolerance", defaults.get("tolerance", DEFAULT_TOLERANCE)))
    checkpoints = []
    last = -1
    for i, cp in enumerate(raw.get("checkpoints", [])):
        cwhere = f"{where}.checkpoints[{i}]"
        cframe = parse_int(_require(cp, "frame", cwhere))
        if cframe <= last or cframe > frames:
            raise RegistryError(f"{cwhere}: frames must increase and stay within the tape ({cframe})")
        last = cframe
        checkpoints.append(Checkpoint(
            name=str(_require(cp, "name", cwhere)), frame=cframe,
            tolerance=parse_int(cp.get("tolerance", tol_default)),
            expect=parse_expect(_require(cp, "expect", cwhere), cwhere), note=cp.get("note", "")))
    final = raw.get("final", {})
    reopen = raw.get("reopen")
    earned = raw.get("earned_rom") or {}
    return Route(
        id=rid, title=raw.get("title", rid),
        tape_path=expand_path(_require(tape, "path", f"{where}.tape")),
        tape_key=_require(tape, "key", f"{where}.tape"), tape_order=order,
        tape_sha256=tape.get("sha256"), frames=frames,
        seed_path=expand_path(_require(seed, "path", f"{where}.seed_sram")),
        seed_sha256=seed.get("sha256"), checkpoints=checkpoints,
        earned_rom=expand_path(earned["path"]) if earned.get("path") else None,
        earned_rom_sha256=earned.get("sha256"),
        earned_guard_env={k: str(expand_path(v)) if k == "OOS_GAMEPLAY_SELECTION" else v
                          for k, v in earned.get("guard_env", {}).items()},
        final_slot=parse_int(final["slot"]) if "slot" in final else None,
        final_expect=parse_expect(final.get("sram_expect", {}), f"{where}.final", save_fields=True),
        final_sram_sha256=final.get("sram_sha256"),
        reopen_slot=parse_int(reopen["slot"]) if reopen else None,
        reopen_expect=parse_expect(reopen.get("expect", {}), f"{where}.reopen") if reopen else {},
        expected_runtime_s=raw.get("expected_runtime_s"), optional=bool(raw.get("optional", False)),
        evidence=raw.get("evidence", ""),
        slot=parse_int(raw.get("slot", final.get("slot", 1))),
        resume_points=parse_resume_points(raw.get("resume_points", []), frames, where),
        format=fmt, tolerance_px=parse_int(tape["tolerance_px"]) if "tolerance_px" in tape else None,
        rng_anchor=bool(tape.get("rng_anchor", True)),
    )


def parse_resume_points(raw: list[dict[str, Any]], frames: int, where: str) -> list[ResumePoint]:
    points, last = [], 0
    for i, rp in enumerate(raw):
        rwhere = f"{where}.resume_points[{i}]"
        frame = parse_int(_require(rp, "frame", rwhere))
        if frame <= last or frame >= frames:
            raise RegistryError(f"{rwhere}: resume frames must increase inside the tape ({frame})")
        last = frame
        sram = _require(rp, "sram", rwhere)
        points.append(ResumePoint(
            name=str(_require(rp, "name", rwhere)), frame=frame,
            sram_path=expand_path(_require(sram, "path", f"{rwhere}.sram")), sram_sha256=sram.get("sha256"),
            spawn=parse_expect(rp.get("spawn", {}), f"{rwhere}.spawn"), note=rp.get("note", "")))
    return points


def load_registry(path: Path) -> tuple[dict[str, Any], list[Route]]:
    doc = json.loads(Path(path).read_text())
    if doc.get("schema") != REGISTRY_SCHEMA:
        raise RegistryError(f"{path}: schema must be {REGISTRY_SCHEMA}")
    defaults = doc.get("defaults", {})
    routes = [parse_route(r, defaults) for r in doc.get("routes", [])]
    ids = [r.id for r in routes]
    if len(set(ids)) != len(ids):
        raise RegistryError(f"{path}: duplicate route ids")
    return defaults, routes


def load_tape(route: Route) -> list[tuple[str, int]]:
    blob = route.tape_path.read_bytes()
    if route.tape_sha256 and hashlib.sha256(blob).hexdigest() != route.tape_sha256:
        raise RouteRefused(f"tape {route.tape_path} sha256 != {route.tape_sha256}")
    doc: Any = json.loads(blob)
    for part in route.tape_key.split("."):
        doc = doc[part]
    tape = []
    for entry in doc:
        a, b = entry
        button, count = (a, b) if route.tape_order == "button_frames" else (b, a)
        count = int(count)
        if count < 0:
            raise RouteRefused(f"negative frame count in {route.tape_path}")
        if count:
            tape.append((str(button or ""), count))
    total = sum(n for _, n in tape)
    if total != route.frames:
        raise RouteRefused(f"tape {route.tape_path} has {total} frames, registry says {route.frames}")
    return tape


# --------------------------------------------------------------------------------------
# Checkpoints


class CheckpointTracker:
    """Match checkpoints against per-frame samples. Pure logic (no emulator)."""

    def __init__(self, checkpoints: Iterable[Checkpoint]):
        self.pending = sorted(checkpoints, key=lambda c: c.frame)
        self.results: list[dict[str, Any]] = []
        self._nominal: dict[str, dict[str, int]] = {}
        self._early: dict[str, int] = {}

    def needed_fields(self, frame: int) -> set[str]:
        names: set[str] = set()
        for cp in self.pending:
            if cp.lo > frame:
                break
            names.update(cp.expect)
        return names

    def window_open(self, frame: int) -> bool:
        return bool(self.pending) and self.pending[0].lo <= frame

    def observe(self, frame: int, read: Callable[[str], int]) -> None:
        still = []
        cache: dict[str, int] = {}

        def get(name: str) -> int:
            if name not in cache:
                cache[name] = read(name)
            return cache[name]

        for cp in self.pending:
            if frame < cp.lo:
                still.append(cp)
                continue
            if frame == cp.frame:
                self._nominal[cp.name] = {k: get(k) for k in cp.expect}
            matched = all(spec_matches(get(k), spec) for k, spec in cp.expect.items())
            if matched and frame < cp.frame:
                # Remember the earliest match but keep looking for the nominal frame.
                self._early.setdefault(cp.name, frame)
                still.append(cp)
                continue
            if matched or (frame >= cp.frame and cp.name in self._early):
                hit = frame if matched and frame == cp.frame else (
                    self._early[cp.name] if cp.name in self._early else frame)
                self.results.append(dict(name=cp.name, status="pass", frame=cp.frame, matched_frame=hit,
                                         delta=hit - cp.frame))
                continue
            if frame >= cp.hi:
                observed = self._nominal.get(cp.name) or {k: get(k) for k in cp.expect}
                mismatch = {k: dict(expected=cp.expect[k], observed=observed[k])
                            for k in cp.expect if not spec_matches(observed[k], cp.expect[k])}
                self.results.append(dict(name=cp.name, status="fail", frame=cp.frame,
                                         window=[cp.lo, cp.hi], observed_at_frame=observed, mismatch=mismatch))
                continue
            still.append(cp)
        self.pending = still

    def finish(self, frame: int, read: Callable[[str], int]) -> list[dict[str, Any]]:
        """Close every window at the end of the tape."""
        for cp in list(self.pending):
            cp.tolerance = 0 if cp.frame > frame else cp.tolerance
        if self.pending:
            self.observe(frame, read)
        for cp in self.pending:
            self.results.append(dict(name=cp.name, status="fail", frame=cp.frame, reason="tape ended"))
        self.pending = []
        return sorted(self.results, key=lambda r: r["frame"])


def check_save_fields(sram: bytes, slot: int, expect: dict[str, dict[str, Any]]) -> dict[str, Any]:
    base = (slot - 1) * SAVE_SLOT_SIZE
    observed, mismatch = {}, {}
    for name, spec in expect.items():
        addr, width = FIELDS[name]
        off = base + addr - SAVE_WRAM_BASE
        value = int.from_bytes(sram[off:off + width], "little") if off + width <= len(sram) else -1
        observed[name] = value
        if not spec_matches(value, spec):
            mismatch[name] = dict(expected=spec, observed=value)
    return dict(slot=slot, observed=observed, mismatch=mismatch, status="fail" if mismatch else "pass")


# --------------------------------------------------------------------------------------
# Lag


def location_key(module: int, indoors: int, room: int, area: int) -> str:
    if module in BOOT_MODULES:
        return "boot"
    return f"room:{room:03X}" if indoors else f"area:{area:02X}"


class LagRecorder:
    """Per-frame location + lag (cpu_profiler $1A delta math), compressed for storage."""

    def __init__(self) -> None:
        self.profiler = CpuProfiler(symbols=None, keep_timeline=False, sample_bosskit=False)
        self.sequence: list[list[Any]] = []    # [frame, key] at each location change
        self.lag_runs: list[list[int]] = []    # [first_frame, length]
        self.frames = 0

    def record(self, frame: int, key: str, nmi_counter: int) -> int:
        sample = self.profiler.record_sample(emu_frame=frame, nmi_counter=nmi_counter, phase=key)
        lag = sample.lag_frames
        if not self.sequence or self.sequence[-1][1] != key:
            self.sequence.append([frame, key])
        if lag:
            # One emulated frame never reports more than one lag frame here.
            if self.lag_runs and self.lag_runs[-1][0] + self.lag_runs[-1][1] == frame:
                self.lag_runs[-1][1] += 1
            else:
                self.lag_runs.append([frame, 1])
        self.frames = frame + 1
        return lag


def summarize_lag(sequence: list[list[Any]], lag_runs: list[list[int]], total_frames: int,
                  cutoff: int | None = None, window: int = LAG_WINDOW) -> dict[str, dict[str, Any]]:
    """Per-location totals and 60-frame window percentiles from the compressed form."""
    end = total_frames if cutoff is None else min(cutoff, total_frames)
    lag_frames = set()
    for start, length in lag_runs:
        lag_frames.update(range(start, min(start + length, end)))
    rooms: dict[str, dict[str, Any]] = {}
    for i, (start, key) in enumerate(sequence):
        if start >= end:
            break
        stop = min(sequence[i + 1][0] if i + 1 < len(sequence) else total_frames, end)
        st = rooms.setdefault(key, dict(frames=0, lag_frames=0, visits=0, max_streak=0, _windows=[]))
        st["visits"] += 1
        st["frames"] += stop - start
        streak = 0
        for w0 in range(start, stop, window):
            w1 = min(w0 + window, stop)
            count = 0
            for f in range(w0, w1):
                if f in lag_frames:
                    count += 1
                    streak += 1
                    st["max_streak"] = max(st["max_streak"], streak)
                else:
                    streak = 0
            st["_windows"].append(count)
            st["lag_frames"] += count
    for st in rooms.values():
        w = st.pop("_windows")
        st["p50"] = round(_percentile(w, 50), 2)
        st["p99"] = round(_percentile(w, 99), 2)
        st["max"] = max(w) if w else 0
    return rooms


def find_divergence(baseline_seq: list[list[Any]], current_seq: list[list[Any]],
                    tolerance: int = DEFAULT_DIVERGENCE_FRAMES) -> dict[str, Any] | None:
    """First location change that differs in key or lands more than `tolerance` frames off."""
    for i, base in enumerate(baseline_seq):
        if i >= len(current_seq):
            return dict(index=i, frame=base[0], baseline=base, current=None)
        cur = current_seq[i]
        if cur[1] != base[1] or abs(cur[0] - base[0]) > tolerance:
            return dict(index=i, frame=min(cur[0], base[0]), baseline=base, current=cur)
    if len(current_seq) > len(baseline_seq):
        cur = current_seq[len(baseline_seq)]
        return dict(index=len(baseline_seq), frame=cur[0], baseline=None, current=cur)
    return None


def exceeds(base: float, cur: float, pct: float, abs_frames: float) -> bool:
    return cur > base * (1.0 + pct) and (cur - base) > abs_frames


def compare_lag(baseline: dict[str, Any], current: dict[str, Any], *, pct: float = DEFAULT_LAG_PCT,
                abs_frames: float = DEFAULT_LAG_ABS,
                divergence_tolerance: int = DEFAULT_DIVERGENCE_FRAMES) -> dict[str, Any]:
    """Compare compressed lag records (sequence, lag_runs, frames) of baseline and candidate."""
    divergence = find_divergence(baseline["sequence"], current["sequence"], divergence_tolerance)
    cutoff = divergence["frame"] if divergence else None
    base_rooms = summarize_lag(baseline["sequence"], baseline["lag_runs"], baseline["frames"], cutoff)
    cur_rooms = summarize_lag(current["sequence"], current["lag_runs"], current["frames"], cutoff)
    full_cur = summarize_lag(current["sequence"], current["lag_runs"], current["frames"])
    rows, regressions = [], []
    for key in sorted(set(base_rooms) | set(cur_rooms)):
        b, c = base_rooms.get(key), cur_rooms.get(key)
        row: dict[str, Any] = dict(location=key)
        if b is None or c is None:
            row["status"] = "new" if b is None else "missing"
            row["baseline"], row["current"] = b, c
            rows.append(row)
            continue
        deltas = {m: round(c[m] - b[m], 2) for m in LAG_METRICS}
        failed = [m for m in LAG_METRICS if exceeds(b[m], c[m], pct, abs_frames)]
        row.update(status="regressed" if failed else "ok", failed_metrics=failed, deltas=deltas,
                   baseline={m: b[m] for m in (*LAG_METRICS, "frames")},
                   current={m: c[m] for m in (*LAG_METRICS, "frames")})
        rows.append(row)
        if failed:
            regressions.append(row)
    post = sorted(k for k in full_cur if k not in cur_rooms) if cutoff is not None else []
    return dict(divergence=divergence, compared_until=cutoff, rows=rows, regressions=regressions,
                post_divergence_locations=post, thresholds=dict(pct=pct, abs_frames=abs_frames),
                total_lag=dict(baseline=sum(r["lag_frames"] for r in base_rooms.values()),
                               current=sum(r["lag_frames"] for r in cur_rooms.values())))


# --------------------------------------------------------------------------------------
# Segments


def plan_segments(route: Route) -> list[Segment]:
    """Split the tape at each resume point. A checkpoint belongs to the segment whose
    (start, end] range holds its nominal frame; the last segment owns final/reopen."""
    starts: list[tuple[int, ResumePoint | None]] = [(0, None)] + [(rp.frame, rp) for rp in route.resume_points]
    segments = []
    for i, (start, rp) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else route.frames
        cps = [cp for cp in route.checkpoints if (start < cp.frame <= end) or (i == 0 and cp.frame == 0)]
        name = f"{i:02d}_{rp.name if rp else 'cold_boot'}"
        segments.append(Segment(index=i, name=name, start=start, end=end, resume=rp, checkpoints=cps,
                                last=i == len(starts) - 1))
    return segments


def segment_play_end(seg: Segment, route_frames: int) -> int:
    """Frames to play: the segment, plus overrun so its checkpoint windows can close."""
    hi = max([seg.end] + [cp.hi for cp in seg.checkpoints])
    return min(route_frames, hi)


def slice_tape(tape: list[tuple[str, int]], start: int, end: int) -> list[tuple[str, int]]:
    """Inputs covering tape frame indices [start, end)."""
    out, frame = [], 0
    for buttons, count in tape:
        lo, hi = max(frame, start), min(frame + count, end)
        if hi > lo:
            out.append((buttons, hi - lo))
        frame += count
        if frame >= end:
            break
    return out


def slice_record(record: dict[str, Any], start: int, end: int) -> dict[str, Any]:
    """Restrict a compressed lag record (sequence, lag_runs) to frames [start, end)."""
    seq = record["sequence"]
    active = None
    sliced = []
    for frame, key in seq:
        if frame <= start:
            active = key
        elif frame < end:
            sliced.append([frame, key])
    if active is not None:
        sliced.insert(0, [start, active])
    runs = []
    for first, length in record["lag_runs"]:
        lo, hi = max(first, start), min(first + length, end)
        if hi > lo:
            runs.append([lo, hi - lo])
    return dict(frames=min(end, record["frames"]), sequence=sliced, lag_runs=runs)


def spawn_check(observed: dict[str, int], spawn: dict[str, dict[str, Any]]) -> dict[str, Any]:
    mismatch = {k: dict(expected=spec, observed=observed.get(k)) for k, spec in spawn.items()
                if k not in observed or not spec_matches(observed[k], spec)}
    return dict(status="fail" if mismatch else "pass", observed=observed, mismatch=mismatch)


def spawn_spec(state: dict[str, int], slack: int = 4) -> dict[str, Any]:
    """Registry spawn expectation from the tape's state at the resume frame."""
    spec: dict[str, Any] = dict(indoors=state["indoors"])
    if state["indoors"]:
        spec["room"] = f"0x{state['room']:03X}"
    else:
        spec["area"] = f"0x{state['area']:02X}"
    for axis in ("x", "y"):
        spec[axis] = {"min": state[axis] - slack, "max": state[axis] + slack}
    return spec


# --------------------------------------------------------------------------------------
# Emulator replay


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _GuardEnv:
    def __init__(self, env: dict[str, str]):
        self.env, self.saved = env, {}

    def __enter__(self):
        for k, v in self.env.items():
            self.saved[k] = os.environ.get(k)
            os.environ[k] = v

    def __exit__(self, *_):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class _Player:
    """Frame-by-frame tape playback with lag, checkpoint and trace bookkeeping."""

    def __init__(self, lg: Any, rt: Any, *, tracker: CheckpointTracker, lag: LagRecorder, trace: bool,
                 artifacts: Path | None, tag: str):
        self.lg, self.rt = lg, rt
        self.tracker, self.lag, self.trace, self.artifacts, self.tag = tracker, lag, trace, artifacts, tag
        self.ctx = rt._check_open()
        self.read8 = rt.lib.gauntlet_read_wram8
        self.run_frame = rt.lib.gauntlet_run_frame
        self.stats = lg.GauntletFrameStats()
        self.events: list[dict[str, Any]] = []
        self.trace_rows: list[dict[str, Any]] = []
        self._last_key = None
        self._game_over = False

    def read(self, name: str) -> int:
        addr, width = FIELDS[name]
        v = self.read8(self.ctx, addr)
        if width == 2:
            v |= self.read8(self.ctx, addr + 1) << 8
        return int(v)

    def state(self, names: Iterable[str] = TRACE_FIELDS) -> dict[str, int]:
        return {n: self.read(n) for n in names}

    def play(self, tape: list[tuple[str, int]], frame: int, *, lag_until: int | None = None,
             on_frame: Callable[[int], None] | None = None) -> int:
        """Play `tape` starting at tape frame `frame`; returns the frame count after it."""
        rt, ctx, read8 = self.rt, self.ctx, self.read8
        for buttons, count in tape:
            rt.set_buttons(buttons)
            for _ in range(count):
                self.run_frame(ctx, C.byref(self.stats))
                module = read8(ctx, 0x7E0010)
                key = location_key(module, read8(ctx, 0x7E001B),
                                   read8(ctx, 0x7E00A0) | (read8(ctx, 0x7E00A1) << 8), read8(ctx, 0x7E008A))
                if lag_until is None or frame < lag_until:
                    self.lag.record(frame, key, read8(ctx, 0x7E001A))
                if self.trace and key != self._last_key:
                    self.trace_rows.append(dict(frame=frame, location=key, **self.state()))
                self._last_key = key
                if module == GAME_OVER_MODULE and not self._game_over:
                    self._game_over = True
                    self.events.append(dict(frame=frame, event="game_over", location=key))
                frame += 1
                if self.tracker.window_open(frame):
                    before = {r["name"] for r in self.tracker.results}
                    self.tracker.observe(frame, self.read)
                    for r in self.tracker.results:
                        if r["name"] not in before and r["status"] == "fail" and self.artifacts is not None:
                            self.artifacts.mkdir(parents=True, exist_ok=True)
                            rt.save_screenshot(self.artifacts / f"{self.tag}_{r['name']}_fail.png", scale=1)
                if on_frame is not None:
                    on_frame(frame)
                    rt.set_buttons(buttons)  # a branch inside on_frame may have changed the pad
            rt.set_buttons("")
        return frame


def _open_runtime(lg: Any, rom_bytes: bytes, guard_env: dict[str, str] | None) -> Any:
    try:
        with _GuardEnv(guard_env or {}):
            return lg.LakeSnesRuntime(rom_bytes)
    except ValueError as error:  # gameplay_cartridge guard
        raise RouteRefused(f"cartridge guard refused {_sha(rom_bytes)[:12]}: {error}") from error


def _read_seed(path: Path, sha: str | None, what: str) -> bytes:
    data = path.read_bytes()
    if sha and _sha(data) != sha:
        raise RouteRefused(f"{what} {path} sha256 {_sha(data)} != {sha}")
    return data


def _finish_save_checks(out: dict[str, Any], lg: Any, rom_bytes: bytes, sram: bytes, route: Route,
                        guard_env: dict[str, str] | None) -> None:
    out["sram_sha256"] = _sha(sram)
    out["sram_hash_match"] = (out["sram_sha256"] == route.final_sram_sha256) if route.final_sram_sha256 else None
    if route.final_slot is not None and route.final_expect:
        out["final"] = check_save_fields(sram, route.final_slot, route.final_expect)
    if route.reopen_slot is not None:
        out["reopen"] = _reopen(lg, rom_bytes, sram, route, guard_env or {})


def replay_route(route: Route, rom_bytes: bytes, *, artifacts: Path | None = None,
                 trace: bool = False, guard_env: dict[str, str] | None = None) -> dict[str, Any]:
    """--full: run one whole route on one cartridge and return the raw observations."""
    import lakesnes_gauntlet as lg  # lazy: compiles/loads the C shim

    t0 = time.monotonic()
    out: dict[str, Any] = dict(route=route.id, rom_sha256=_sha(rom_bytes), frames=route.frames)
    tape = load_tape(route)
    seed = _read_seed(route.seed_path, route.seed_sha256, "seed")
    out["seed_sha256"] = _sha(seed)
    rt = _open_runtime(lg, rom_bytes, guard_env)
    tracker, lag = CheckpointTracker(route.checkpoints), LagRecorder()
    try:
        if not rt.load_sram(seed):
            raise RouteRefused("emulator rejected seed SRAM")
        rt.reset(hard=True)
        player = _Player(lg, rt, tracker=tracker, lag=lag, trace=trace, artifacts=artifacts, tag=route.id)
        frame = player.play(tape, 0)
        rt.frames_run += frame
        out["checkpoints"] = tracker.finish(frame, player.read)
        out["end_state"] = player.state()
        sram = rt.read_sram()
        if artifacts is not None:
            artifacts.mkdir(parents=True, exist_ok=True)
            rt.save_screenshot(artifacts / f"{route.id}_end.png", scale=1)
            (artifacts / f"{route.id}_end.srm").write_bytes(sram)
    finally:
        rt.close()
    _finish_save_checks(out, lg, rom_bytes, sram, route, guard_env)
    out["events"] = player.events
    out["lag_record"] = dict(frames=lag.frames, sequence=lag.sequence, lag_runs=lag.lag_runs,
                             total_lag=lag.profiler.total_lag_frames, max_streak=lag.profiler.max_lag_streak)
    if trace:
        out["trace"] = player.trace_rows
    out["wall_seconds"] = round(time.monotonic() - t0, 1)
    return out


def replay_segment(route: Route, seg: Segment, rom_bytes: bytes, *, artifacts: Path | None = None,
                   trace: bool = False, guard_env: dict[str, str] | None = None) -> dict[str, Any]:
    """Default mode: one segment. Segment 0 hard-resets from the route battery like --full;
    later segments cold-boot the resume battery through title/file select to the spawn,
    check the spawn, then play only this segment's slice of the tape."""
    import lakesnes_gauntlet as lg

    t0 = time.monotonic()
    out: dict[str, Any] = dict(route=route.id, segment=seg.name, index=seg.index, start=seg.start, end=seg.end,
                               rom_sha256=_sha(rom_bytes), resume=seg.resume.name if seg.resume else None)
    tape = load_tape(route)
    play_end = segment_play_end(seg, route.frames)
    tracker, lag = CheckpointTracker(seg.checkpoints), LagRecorder()
    rt = _open_runtime(lg, rom_bytes, guard_env)
    tag = f"{route.id}_{seg.name}"
    sram = b""
    try:
        player = _Player(lg, rt, tracker=tracker, lag=lag, trace=trace, artifacts=artifacts, tag=tag)
        if seg.resume is None:
            seed = _read_seed(route.seed_path, route.seed_sha256, "seed")
            if not rt.load_sram(seed):
                raise RouteRefused("emulator rejected seed SRAM")
            rt.reset(hard=True)
        else:
            battery = _read_seed(seg.resume.sram_path, seg.resume.sram_sha256, "resume battery")
            if not rt.load_sram(battery):
                raise RouteRefused("emulator rejected resume SRAM")
            try:
                rt.boot_to_playable(slot=route.slot, use_cache=False, seed_sram=False)
            except RuntimeError as error:
                out["spawn"] = dict(status="fail", error=str(error))
            else:
                out["spawn"] = spawn_check(player.state(), seg.resume.spawn)
            if out["spawn"]["status"] != "pass":
                if artifacts is not None:
                    artifacts.mkdir(parents=True, exist_ok=True)
                    rt.save_screenshot(artifacts / f"{tag}_spawn_fail.png", scale=1)
                out.update(checkpoints=[dict(name=cp.name, status="fail", frame=cp.frame, reason="not played: spawn mismatch")
                                        for cp in seg.checkpoints], events=[], end_state=player.state(),
                           lag_record=None, wall_seconds=round(time.monotonic() - t0, 1))
                return out
        if seg.start:
            player._last_key = None
        frame = player.play(slice_tape(tape, seg.start, play_end), seg.start, lag_until=seg.end)
        rt.frames_run += frame - seg.start
        out["checkpoints"] = tracker.finish(frame, player.read)
        out["end_state"] = player.state()
        if seg.last:
            sram = rt.read_sram()
            if artifacts is not None:
                artifacts.mkdir(parents=True, exist_ok=True)
                rt.save_screenshot(artifacts / f"{tag}_end.png", scale=1)
                (artifacts / f"{route.id}_end.srm").write_bytes(sram)
    finally:
        rt.close()
    if seg.last:
        _finish_save_checks(out, lg, rom_bytes, sram, route, guard_env)
    out["events"] = player.events
    out["lag_record"] = dict(frames=min(lag.frames, seg.end), sequence=lag.sequence, lag_runs=lag.lag_runs,
                             total_lag=lag.profiler.total_lag_frames, max_streak=lag.profiler.max_lag_streak)
    if trace:
        out["trace"] = player.trace_rows
    out["wall_seconds"] = round(time.monotonic() - t0, 1)
    return out


def replay_v2(route: Route, rom_bytes: bytes, *, artifacts: Path | None = None, trace: bool = False,
              guard_env: dict[str, str] | None = None) -> dict[str, Any]:
    """--format v2: boot the route battery by state, anchor seed/frame counter, play game-frame rows.

    Checkpoint ``frame`` values are row counts (rows played so far). Key drift is
    reported as info (``v2.first_divergence``); pass/fail stays semantic."""
    import lakesnes_gauntlet as lg
    import route_tape as rtp

    t0 = time.monotonic()
    out: dict[str, Any] = dict(route=route.id, rom_sha256=_sha(rom_bytes), frames=route.frames, format="v2")
    doc = rtp.load_doc(route.tape_path, route.tape_sha256)
    if len(doc["steps"]) != route.frames:
        raise RouteRefused(f"tape {route.tape_path} has {len(doc['steps'])} rows, registry says {route.frames}")
    seed = _read_seed(route.seed_path, route.seed_sha256, "seed")
    out["seed_sha256"] = _sha(seed)
    rt = _open_runtime(lg, rom_bytes, guard_env)
    tracker = CheckpointTracker(route.checkpoints)
    events: list[dict[str, Any]] = []
    trace_rows: list[dict[str, Any]] = []
    try:
        rtp.boot_start(rt, seed, route.slot)
        emu = rtp.LakeSnesEmu(rt)
        rtp.start_anchor(emu)
        engine = rtp.Engine(emu, pad_timing=rtp.pad_timing_of(doc))

        def read(name: str) -> int:
            addr, width = FIELDS[name]
            return emu.r8(addr) if width == 1 else emu.r16(addr)

        last = [None]

        def on_row(step: int) -> None:
            module = emu.r8(0x7E0010)
            if module == GAME_OVER_MODULE and not any(e["event"] == "game_over" for e in events):
                events.append(dict(frame=step, event="game_over", key=engine.key().as_list()))
            if trace:
                k = engine.key()
                loc = (k.indoors, k.loc)
                if loc != last[0]:
                    trace_rows.append(dict(frame=step, **{n: read(n) for n in TRACE_FIELDS}))
                    last[0] = loc
            if tracker.window_open(step):
                before = {r["name"] for r in tracker.results}
                tracker.observe(step, read)
                for r in tracker.results:
                    if r["name"] not in before and r["status"] == "fail" and artifacts is not None:
                        artifacts.mkdir(parents=True, exist_ok=True)
                        rt.save_screenshot(artifacts / f"{route.id}_{r['name']}_fail.png", scale=1)

        tol = route.tolerance_px if route.tolerance_px is not None else int(doc.get("tolerance_px", rtp.DEFAULT_TOL_PX))
        summary = rtp.replay_steps(engine, doc["steps"], tol=tol, rng_anchor=route.rng_anchor, on_row=on_row)
        if summary["status"] != "complete":
            events.append(dict(frame=summary["rows_played"], event="stalled", error=summary["error"]))
        rt.frames_run += engine.hw_frames
        out["checkpoints"] = tracker.finish(summary["rows_played"], read)
        out["end_state"] = {n: read(n) for n in TRACE_FIELDS}
        sram = rt.read_sram()
        if artifacts is not None:
            artifacts.mkdir(parents=True, exist_ok=True)
            rt.save_screenshot(artifacts / f"{route.id}_end.png", scale=1)
            (artifacts / f"{route.id}_end.srm").write_bytes(sram)
    finally:
        rt.close()
    _finish_save_checks(out, lg, rom_bytes, sram, route, guard_env)
    out["events"] = events
    out["v2"] = summary
    if trace:
        out["trace"] = trace_rows
    out["wall_seconds"] = round(time.monotonic() - t0, 1)
    return out


def _verify_resume(route: Route, registry: dict[str, Any], rom_bytes: bytes,
                   guard_env: dict[str, str] | None) -> dict[str, Any]:
    """Replay from a candidate resume point to the next checkpoint (or tape end) on the
    earned cartridge; the point is usable only if every checkpoint in that stretch passes."""
    import dataclasses

    rp = parse_resume_points([registry], route.frames, route.id)[0]
    nxt = [cp for cp in route.checkpoints if cp.frame > rp.frame][:1]
    end = nxt[0].frame if nxt else route.frames
    seg = Segment(index=1, name=f"verify_{rp.name}", start=rp.frame, end=end, resume=rp, checkpoints=nxt,
                  last=not nxt)
    raw = replay_segment(dataclasses.replace(route, resume_points=[rp]), seg, rom_bytes, guard_env=guard_env)
    failed = [c["name"] for c in raw.get("checkpoints", []) if c["status"] != "pass"]
    if (raw.get("spawn") or {}).get("status") == "fail":
        failed.append("spawn")
    return dict(status="fail" if failed else "pass", until=end, failed=failed)


# Save and Quit as the earned tapes do it: SELECT opens the save menu (module $0E),
# cursor $1CE8 = 1 is "Save and Quit", A confirms, the game writes SRAM and returns to title.
SAVE_MENU_CURSOR = 0x7E1CE8


def _scripted_save_and_quit(rt: Any) -> bool:
    rt.step(4, "SELECT")
    for _ in range(120):
        if rt.u8(0x7E0010) == 0x0E:
            break
        rt.step(1)
    else:
        return False
    rt.step(30)
    for _ in range(4):
        if rt.u8(SAVE_MENU_CURSOR) == 1:
            break
        rt.step(4, "DOWN")
        rt.step(12)
    if rt.u8(SAVE_MENU_CURSOR) != 1:
        return False
    rt.step(4, "A")
    for _ in range(900):
        if rt.u8(0x7E0010) in (0x00, 0x01):
            rt.step(60)
            return True
        rt.step(1)
    return False


def _settled(player: _Player) -> bool:
    return (player.read8(player.ctx, 0x7E0010) in (0x07, 0x09) and player.read8(player.ctx, 0x7E0011) == 0
            and player.read8(player.ctx, 0x7E0013) == 0x0F and player.read8(player.ctx, 0x7E1CD8) == 0)


def plan_resume_points(route: Route, rom_bytes: bytes, out_dir: Path, *, guard_env: dict[str, str] | None,
                       settle_limit: int = 600) -> dict[str, Any]:
    """On the earned cartridge: at each checkpoint and each dungeon arrival, wait for the
    first settled frame, branch a scripted Save and Quit, and keep the battery when a cold
    boot of it spawns Link where the tape stands at that frame. The main replay is
    restored after each branch (state and SRAM), so the tape itself is unaffected."""
    import lakesnes_gauntlet as lg

    tape = load_tape(route)
    seed = _read_seed(route.seed_path, route.seed_sha256, "seed")
    rt = _open_runtime(lg, rom_bytes, guard_env)
    candidates: dict[int, str] = {cp.frame: cp.name for cp in route.checkpoints}
    found: list[dict[str, Any]] = []
    pending: list[tuple[int, str]] = []
    prev_module = [None]
    try:
        if not rt.load_sram(seed):
            raise RouteRefused(f"emulator rejected seed SRAM (load_sram returned False, size={len(seed)})")
        rt.reset(hard=True)
        player = _Player(lg, rt, tracker=CheckpointTracker([]), lag=LagRecorder(), trace=False, artifacts=None,
                         tag=route.id)

        def on_frame(frame: int) -> None:
            module = player.read8(player.ctx, 0x7E0010)
            if prev_module[0] == 0x06 and module == 0x07:
                pending.append((frame, f"enter_{player.read('room'):03X}_f{frame}"))
            prev_module[0] = module
            if frame in candidates:
                pending.append((frame, candidates[frame]))
            if not pending or frame >= route.frames - 1:
                return
            first, name = pending[0]
            if frame - first > settle_limit:
                pending.pop(0)
                return
            if not _settled(player):
                return
            pending.clear()
            if found and found[-1]["frame"] == frame:
                return
            state_at = player.state()
            snap, sram_before = rt.save_state(), rt.read_sram()
            ok = _scripted_save_and_quit(rt)
            battery = rt.read_sram() if ok else b""
            savestate_guard.require_matching_savestate_bytes(snap, rom_sha256=rt.rom_sha256)
            rt.load_state(snap)
            if not rt.load_sram(sram_before):
                raise RouteRefused(
                    f"emulator rejected restored SRAM at {name} (f{frame}) "
                    f"(load_sram returned False, size={len(sram_before)})"
                )
            if ok and battery != sram_before:
                found.append(dict(name=name, frame=frame, state=state_at, battery=battery))

        player.play(tape, 0, on_frame=on_frame)
    finally:
        rt.close()
    kept, rejected = [], []
    route_dir = out_dir / route.id
    route_dir.mkdir(parents=True, exist_ok=True)
    for cand in found:
        rt = _open_runtime(lg, rom_bytes, guard_env)
        try:
            if not rt.load_sram(cand["battery"]):
                spawned = {
                    "error": (
                        f"emulator rejected candidate resume SRAM "
                        f"(load_sram returned False, size={len(cand['battery'])})"
                    )
                }
            else:
                try:
                    rt.boot_to_playable(slot=route.slot, use_cache=False, seed_sram=False)
                    spawned = {n: (rt.u8(FIELDS[n][0]) if FIELDS[n][1] == 1 else rt.u16(FIELDS[n][0]))
                               for n in TRACE_FIELDS}
                except RuntimeError as error:
                    spawned = {"error": str(error)}
        finally:
            rt.close()
        spec = spawn_spec(cand["state"])
        check = spawn_check(spawned, parse_expect(spec, cand["name"])) if "error" not in spawned else \
            dict(status="fail", mismatch=spawned)
        row = dict(name=cand["name"], frame=cand["frame"], tape_state=cand["state"], spawned=spawned,
                   check=check["status"], mismatch=check["mismatch"])
        if check["status"] == "pass":
            path = route_dir / f"{cand['name']}.srm"
            path.write_bytes(cand["battery"])
            row["registry"] = dict(name=cand["name"], frame=cand["frame"],
                                   sram=dict(path=str(path), sha256=_sha(cand["battery"])), spawn=spec)
            # The spawn matching is not enough: the boot leaves RNG ($0FA1, H/V-counter seeded)
            # and $1A different from the original run, so the tape must still reach the next
            # checkpoint on the earned cartridge before the point is kept.
            row["determinism"] = _verify_resume(route, row["registry"], rom_bytes, guard_env)
            if row["determinism"]["status"] != "pass":
                path.unlink()
                row["check"] = "tape_desync"
                rejected.append(row)
                continue
            kept.append(row)
        else:
            rejected.append(row)
    plan = dict(route=route.id, rom_sha256=_sha(rom_bytes), kept=kept, rejected=rejected)
    (route_dir / "plan.json").write_text(json.dumps(plan, indent=1) + "\n")
    return plan


def _reopen(lg: Any, rom_bytes: bytes, sram: bytes, route: Route, guard_env: dict[str, str]) -> dict[str, Any]:
    with _GuardEnv(guard_env):
        rt = lg.LakeSnesRuntime(rom_bytes)
    try:
        if not rt.load_sram(sram):
            return dict(
                status="fail",
                slot=route.reopen_slot,
                error=f"emulator rejected reopen SRAM (load_sram returned False, size={len(sram)})",
            )
        try:
            rt.boot_to_playable(slot=route.reopen_slot, use_cache=False, seed_sram=False)
        except RuntimeError as error:
            return dict(status="fail", slot=route.reopen_slot, error=str(error))
        observed, mismatch = {}, {}
        for name, spec in route.reopen_expect.items():
            addr, width = FIELDS[name]
            v = rt.u8(addr) if width == 1 else rt.u16(addr)
            observed[name] = v
            if not spec_matches(v, spec):
                mismatch[name] = dict(expected=spec, observed=v)
        return dict(status="fail" if mismatch else "pass", slot=route.reopen_slot, observed=observed,
                    mismatch=mismatch)
    finally:
        rt.close()


# --------------------------------------------------------------------------------------
# Gate


def baseline_path(baseline_dir: Path, route_id: str) -> Path:
    return baseline_dir / f"lag_{route_id}.json"


def make_baseline(route: Route, raw: dict[str, Any]) -> dict[str, Any]:
    rec = raw["lag_record"]
    return dict(schema=BASELINE_SCHEMA, route=route.id, rom_sha256=raw["rom_sha256"],
                seed_sha256=raw["seed_sha256"], frames=rec["frames"], window=LAG_WINDOW,
                total_lag=rec["total_lag"], max_streak=rec["max_streak"],
                rooms=summarize_lag(rec["sequence"], rec["lag_runs"], rec["frames"]),
                sequence=rec["sequence"], lag_runs=rec["lag_runs"])


def dump_baseline(doc: dict[str, Any]) -> str:
    """Readable header and rooms; the long frame lists stay on one line each."""
    head = {k: v for k, v in doc.items() if k not in ("sequence", "lag_runs")}
    text = json.dumps(head, indent=1)[:-2]
    for key in ("sequence", "lag_runs"):
        text += f',\n "{key}": ' + json.dumps(doc[key], separators=(",", ":"))
    return text + "\n}\n"


def semantic_status(raw: dict[str, Any]) -> tuple[str, list[str]]:
    reasons = [f"checkpoint {c['name']} (f{c['frame']})" for c in raw.get("checkpoints", []) if c["status"] != "pass"]
    if raw.get("final", {}).get("status") == "fail":
        reasons.append(f"final SRAM fields {sorted(raw['final']['mismatch'])}")
    if raw.get("reopen", {}).get("status") == "fail":
        err = raw["reopen"].get("error")
        reasons.append(f"cold reopen ({err})" if err else "cold reopen")
    return ("fail" if reasons else "pass"), reasons


def evaluate(route: Route, raw: dict[str, Any], baseline: dict[str, Any] | None, *, pct: float,
             abs_frames: float, update: bool, baseline_dir: Path) -> dict[str, Any]:
    status, reasons = semantic_status(raw)
    result = dict(route=route.id, title=route.title, status=status, reasons=reasons,
                  rom_sha256=raw["rom_sha256"], wall_seconds=raw["wall_seconds"],
                  expected_runtime_s=route.expected_runtime_s, checkpoints=raw["checkpoints"],
                  final=raw.get("final"), reopen=raw.get("reopen"), events=raw["events"],
                  info=dict(sram_sha256=raw["sram_sha256"], sram_hash_match=raw["sram_hash_match"],
                            end_state=raw["end_state"]))
    if raw.get("lag_record"):
        result["info"].update(total_lag=raw["lag_record"]["total_lag"], max_lag_streak=raw["lag_record"]["max_streak"])
    if raw.get("v2"):
        result["mode"] = "v2"
        result["v2"] = raw["v2"]
    if "trace" in raw:
        result["trace"] = raw["trace"]
    if baseline is not None and baseline.get("schema") == BASELINE_SCHEMA and raw.get("lag_record"):
        lag = compare_lag(baseline, raw["lag_record"], pct=pct, abs_frames=abs_frames)
        lag["baseline_rom_sha256"] = baseline.get("rom_sha256")
        result["lag"] = lag
        if lag["regressions"] and status == "pass":
            result["status"] = "lag_regression"
        result["reasons"] += [f"lag {r['location']} {r['failed_metrics']} {r['deltas']}" for r in lag["regressions"]]
    else:
        result["lag"] = None
    if update:
        if status == "pass":
            path = baseline_path(baseline_dir, route.id)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(dump_baseline(make_baseline(route, raw)))
            result["baseline_written"] = str(path)
        else:
            result["baseline_written"] = None
    return result


def evaluate_segment(route: Route, raw: dict[str, Any], baseline: dict[str, Any] | None, *, pct: float,
                     abs_frames: float) -> dict[str, Any]:
    reasons = []
    if raw.get("spawn", {}).get("status") == "fail":
        reasons.append(f"resume spawn mismatch {sorted(raw['spawn'].get('mismatch') or {}) or raw['spawn'].get('error')}")
    reasons += [f"checkpoint {c['name']} (f{c['frame']})" for c in raw.get("checkpoints", []) if c["status"] != "pass"]
    if (raw.get("final") or {}).get("status") == "fail":
        reasons.append(f"final SRAM fields {sorted(raw['final']['mismatch'])}")
    if (raw.get("reopen") or {}).get("status") == "fail":
        err = raw["reopen"].get("error")
        reasons.append(f"cold reopen ({err})" if err else "cold reopen")
    seg = dict(route=route.id, segment=raw["segment"], index=raw["index"], start=raw["start"], end=raw["end"],
               resume=raw["resume"], status="fail" if reasons else "pass", reasons=reasons,
               spawn=raw.get("spawn"), checkpoints=raw.get("checkpoints"), final=raw.get("final"),
               reopen=raw.get("reopen"), events=raw.get("events"), end_state=raw.get("end_state"),
               wall_seconds=raw.get("wall_seconds"), lag=None)
    if "sram_sha256" in raw:
        seg["info"] = dict(sram_sha256=raw["sram_sha256"], sram_hash_match=raw["sram_hash_match"])
    if "trace" in raw:
        seg["trace"] = raw["trace"]
    if baseline is not None and raw.get("lag_record"):
        base = slice_record(baseline, raw["start"], raw["end"])
        lag = compare_lag(base, raw["lag_record"], pct=pct, abs_frames=abs_frames)
        seg["lag"] = lag
        if lag["regressions"]:
            if seg["status"] == "pass":
                seg["status"] = "lag_regression"
            seg["reasons"] += [f"lag {r['location']} {r['failed_metrics']} {r['deltas']}" for r in lag["regressions"]]
    return seg


def combine_segments(route: Route, segs: list[dict[str, Any]]) -> dict[str, Any]:
    segs = sorted(segs, key=lambda s: s.get("index", 0))
    statuses = [s["status"] for s in segs]
    if any(s in ("refused", "error") for s in statuses):
        status = "refused" if "refused" in statuses else "error"
    elif "fail" in statuses:
        status = "fail"
    elif "lag_regression" in statuses:
        status = "lag_regression"
    else:
        status = "pass"
    reasons = [f"{s.get('segment', '?')}: {r}" for s in segs for r in s.get("reasons", [])]
    return dict(route=route.id, title=route.title, mode="segments", status=status, reasons=reasons,
                wall_seconds=round(sum(s.get("wall_seconds") or 0 for s in segs), 1),
                expected_runtime_s=route.expected_runtime_s, segments=segs)


def _load_rom(route: Route, rom_path: str | None, use_earned: bool) -> tuple[bytes, dict[str, str]]:
    if use_earned:
        if route.earned_rom is None:
            raise RouteRefused("route has no earned_rom")
        rom_bytes = route.earned_rom.read_bytes()
        if route.earned_rom_sha256 and _sha(rom_bytes) != route.earned_rom_sha256:
            raise RouteRefused(f"earned ROM {route.earned_rom} sha256 changed")
        return rom_bytes, route.earned_guard_env
    return Path(rom_path).read_bytes(), {}


def _load_baseline(baseline_dir: Path, route: Route) -> dict[str, Any] | None:
    path = baseline_path(baseline_dir, route.id)
    if not path.is_file():
        return None
    doc = json.loads(path.read_text())
    return doc if doc.get("schema") == BASELINE_SCHEMA else None


def _worker(args: tuple) -> dict[str, Any]:
    (route, seg_index, rom_path, use_earned, artifacts, trace, pct, abs_frames, update, baseline_dir) = args
    t0 = time.monotonic()
    try:
        rom_bytes, guard_env = _load_rom(route, rom_path, use_earned)
        if route.format == "v2":
            raw = replay_v2(route, rom_bytes, artifacts=artifacts, trace=trace, guard_env=guard_env)
            return evaluate(route, raw, None, pct=pct, abs_frames=abs_frames, update=False,
                            baseline_dir=baseline_dir)
        if seg_index is None:
            raw = replay_route(route, rom_bytes, artifacts=artifacts, trace=trace, guard_env=guard_env)
            baseline = None if update else _load_baseline(baseline_dir, route)
            return evaluate(route, raw, baseline, pct=pct, abs_frames=abs_frames, update=update,
                            baseline_dir=baseline_dir)
        seg = plan_segments(route)[seg_index]
        raw = replay_segment(route, seg, rom_bytes, artifacts=artifacts, trace=trace, guard_env=guard_env)
        return evaluate_segment(route, raw, _load_baseline(baseline_dir, route), pct=pct, abs_frames=abs_frames)
    except (RouteRefused, FileNotFoundError, KeyError, ValueError) as error:
        status, reason = "refused", str(error)
    except Exception as error:  # noqa: BLE001 - report emulator/driver failures per route
        status, reason = "error", f"{type(error).__name__}: {error}"
    out = dict(route=route.id, title=route.title, status=status, reasons=[reason],
               wall_seconds=round(time.monotonic() - t0, 1), expected_runtime_s=route.expected_runtime_s)
    if seg_index is not None:
        seg = plan_segments(route)[seg_index]
        out.update(segment=seg.name, index=seg_index, start=seg.start, end=seg.end)
    return out


def _plan_worker(args: tuple) -> dict[str, Any]:
    route, out_dir = args
    try:
        rom_bytes, guard_env = _load_rom(route, None, True)
        return plan_resume_points(route, rom_bytes, out_dir, guard_env=guard_env)
    except Exception as error:  # noqa: BLE001
        return dict(route=route.id, error=f"{type(error).__name__}: {error}", kept=[], rejected=[])


def exit_code(results: list[dict[str, Any]]) -> int:
    statuses = {r["status"] for r in results}
    if statuses & {"refused", "error"}:
        return 2
    if statuses & {"fail", "lag_regression"}:
        return 1
    return 0


def _format_body(lines: list[str], r: dict[str, Any], indent: str) -> None:
    if r.get("spawn"):
        sp = r["spawn"]
        lines.append(f"{indent}spawn: {sp['status']} {json.dumps(sp.get('mismatch') or sp.get('error') or {})}")
    for c in r.get("checkpoints") or []:
        if c["status"] == "pass":
            lines.append(f"{indent}ok   {c['name']} f{c['frame']} (matched f{c['matched_frame']}, d{c['delta']:+d})")
        else:
            lines.append(f"{indent}FAIL {c['name']} f{c['frame']} mismatch={json.dumps(c.get('mismatch') or c.get('reason'))}")
    for label in ("final", "reopen"):
        if r.get(label):
            lines.append(f"{indent}{label}: {r[label]['status']} {json.dumps(r[label].get('mismatch') or r[label].get('error') or {})}")
    info = r.get("info")
    if info:
        extra = f" total_lag={info['total_lag']} max_streak={info['max_lag_streak']}" if "total_lag" in info else ""
        lines.append(f"{indent}info: sram={info['sram_sha256'][:8]} hash_match={info['sram_hash_match']}{extra}")
    v2 = r.get("v2")
    if v2:
        fd = v2["first_divergence"]
        lines.append(f"{indent}v2: rows {v2['rows_played']}/{v2['rows']} {v2['status']}; key drift rows "
                     f"{v2['mismatched_rows']}" + (f", first at row {fd['step']} {json.dumps(fd['diff'])}" if fd else "")
                     + f"; transitions {v2['transitions']['count']} (length delta {v2['transitions']['length_delta']:+d},"
                     f" max {v2['transitions']['max_abs_delta']}); rng anchors changed "
                     f"{v2['rng_anchor']['changed']}/{v2['rng_anchor']['applied']}; lag {v2['lag_frames']}/{v2['hw_frames']} hw")
    for e in r.get("events") or []:
        lines.append(f"{indent}event: {e}")
    lag = r.get("lag")
    if lag:
        d = lag["divergence"]
        if d:
            lines.append(f"{indent}location sequence diverged at f{d['frame']}: baseline={d['baseline']} candidate={d['current']}")
        lines.append(f"{indent}lag total {lag['total_lag']['baseline']} -> {lag['total_lag']['current']}"
                     + (f" (compared until f{lag['compared_until']})" if lag["compared_until"] is not None else ""))
        changed = [row for row in lag["rows"] if row["status"] == "ok" and any(row["deltas"].values())]
        for row in lag["regressions"] + changed[:4]:
            lines.append(f"{indent}lag {row['status']:9s} {row['location']}: base={row['baseline']} cur={row['current']}")
    if r.get("baseline_written"):
        lines.append(f"{indent}baseline written: {r['baseline_written']}")
    for reason in r.get("reasons") or []:
        lines.append(f"{indent}reason: {reason}")


def format_text(results: list[dict[str, Any]], rom_label: str) -> str:
    lines = [f"route_gate on {rom_label}"]
    for r in results:
        exp = r.get("expected_runtime_s")
        mode = r.get("mode", "full")
        lines.append(f"- {r['route']} [{mode}]: {r['status'].upper()}  ({r.get('wall_seconds')}s cpu"
                     + (f", expected ~{exp}s)" if exp else ")"))
        if mode == "segments":
            lines.append("    segment                         frames            status")
            for s in r["segments"]:
                lines.append(f"    {s.get('segment', '?'):30s}  {s.get('start', '?')!s:>6}-{s.get('end', '?')!s:<8}  "
                             f"{s['status'].upper()}")
            for s in r["segments"]:
                lines.append(f"  * {s.get('segment', '?')}")
                _format_body(lines, s, "      ")
        else:
            _format_body(lines, r, "    ")
            if not r.get("lag") and r["status"] not in ("refused", "error") and mode != "v2":
                lines.append("    lag: no baseline")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", required=True,
                    help="candidate .sfc, or 'earned' to replay each route on its own earned cartridge")
    ap.add_argument("--routes", type=Path, default=DEFAULT_REGISTRY, help="route registry JSON")
    ap.add_argument("--only", default="", help="comma-separated route ids (default: all non-optional)")
    ap.add_argument("--include-optional", action="store_true", help="also run routes marked optional")
    ap.add_argument("--format", choices=("v1", "v2", "all"), default="v1",
                    help="which routes to run by tape format (default v1; v2 tapes need an RNG-pinned build)")
    ap.add_argument("--full", action="store_true",
                    help="replay each route as one uninterrupted tape (default: segmented at resume points)")
    ap.add_argument("--update-baseline", action="store_true",
                    help="with --full: write lag_<route>.json for routes that pass semantically")
    ap.add_argument("--plan-segments", type=Path, default=None, metavar="DIR",
                    help="with --rom earned: branch a Save and Quit at each checkpoint/dungeon arrival, keep "
                         "batteries whose cold boot spawns where the tape stands, write DIR/<route>/plan.json")
    ap.add_argument("--write-registry", action="store_true",
                    help="with --plan-segments: replace each route's resume_points in --routes")
    ap.add_argument("--baseline-dir", type=Path, default=None, help="default: registry directory")
    ap.add_argument("--json", type=Path, default=None, help="write the full report here ('-' = stdout)")
    ap.add_argument("--jobs", type=int, default=1, help="segments/routes replayed in parallel processes")
    ap.add_argument("--lag-pct", type=float, default=DEFAULT_LAG_PCT, help="relative lag threshold (0.25 = +25%%)")
    ap.add_argument("--lag-abs", type=float, default=DEFAULT_LAG_ABS, help="absolute lag threshold in frames")
    ap.add_argument("--artifacts", type=Path, default=None, help="save end/failed-checkpoint PNGs and end SRAM")
    ap.add_argument("--trace", action="store_true", help="include every location change with fields in the JSON")
    args = ap.parse_args(argv)

    try:
        _defaults, routes = load_registry(args.routes)
    except (RegistryError, OSError, json.JSONDecodeError) as error:
        print(f"route_gate: registry error: {error}", file=sys.stderr)
        return 2
    wanted = [s for s in args.only.split(",") if s]
    unknown = set(wanted) - {r.id for r in routes}
    if unknown:
        print(f"route_gate: unknown route ids {sorted(unknown)}", file=sys.stderr)
        return 2
    if wanted:
        routes = [r for r in routes if r.id in wanted]
    else:
        routes = [r for r in routes if (args.include_optional or not r.optional)
                  and args.format in ("all", r.format)]
    use_earned = args.rom == "earned"
    if not use_earned and not Path(args.rom).is_file():
        print(f"route_gate: no ROM at {args.rom}", file=sys.stderr)
        return 2
    if args.update_baseline and not args.full:
        print("route_gate: --update-baseline needs --full (lag baselines come from uninterrupted runs)",
              file=sys.stderr)
        return 2

    if args.plan_segments is not None:
        if not use_earned:
            print("route_gate: --plan-segments needs --rom earned", file=sys.stderr)
            return 2
        jobs = [(r, args.plan_segments) for r in routes if r.format == "v1"]
        plans = _run(jobs, _plan_worker, args.jobs)
        for plan in plans:
            print(f"- {plan['route']}: kept {[(k['name'], k['frame']) for k in plan['kept']]}"
                  + (f" error {plan['error']}" if plan.get("error") else ""))
            for rej in plan["rejected"]:
                print(f"    rejected {rej['name']} f{rej['frame']}: {json.dumps(rej['mismatch'])}")
        if args.write_registry:
            doc = json.loads(args.routes.read_text())
            by_id = {p["route"]: p for p in plans if not p.get("error")}
            for raw in doc["routes"]:
                if raw["id"] in by_id:
                    raw["resume_points"] = [k["registry"] for k in by_id[raw["id"]]["kept"]]
            args.routes.write_text(json.dumps(doc, indent=1) + "\n")
        return 2 if any(p.get("error") for p in plans) else 0

    baseline_dir = args.baseline_dir or args.routes.parent
    rom_path = None if use_earned else str(Path(args.rom).resolve())
    common = (rom_path, use_earned, args.artifacts, args.trace, args.lag_pct, args.lag_abs,
              args.update_baseline, baseline_dir)
    if args.full:
        jobs = [(r, None, *common) for r in routes]
    else:
        jobs = [(r, None if r.format == "v2" else seg.index, *common)
                for r in routes for seg in (plan_segments(r)[:1] if r.format == "v2" else plan_segments(r))]
    raw_results = _run(jobs, _worker, args.jobs)
    results = []
    for r in routes:
        mine = [x for x in raw_results if x["route"] == r.id]
        if args.full or r.format == "v2":
            results += mine
        else:
            results.append(combine_segments(r, mine))
    rom_label = "earned cartridges" if use_earned else f"{args.rom} ({_sha(Path(args.rom).read_bytes())[:12]})"
    report = dict(schema="oos.route-gate.report.v1", rom=args.rom, rom_label=rom_label,
                  mode="full" if args.full else "segments",
                  thresholds=dict(pct=args.lag_pct, abs_frames=args.lag_abs), results=results,
                  exit_code=exit_code(results))
    if args.json is not None:
        text = json.dumps(report, indent=1) + "\n"
        if str(args.json) == "-":
            sys.stdout.write(text)
        else:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(text)
    if str(args.json) != "-":
        print(format_text(results, rom_label))
    return report["exit_code"]


def _run(jobs: list[tuple], fn: Callable[[tuple], dict[str, Any]], workers: int) -> list[dict[str, Any]]:
    if workers > 1 and len(jobs) > 1:
        with futures.ProcessPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(fn, jobs))
    return [fn(j) for j in jobs]


if __name__ == "__main__":
    sys.exit(main())
