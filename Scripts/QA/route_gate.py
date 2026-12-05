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


def _require(obj: dict[str, Any], key: str, where: str) -> Any:
    if key not in obj:
        raise RegistryError(f"{where}: missing {key!r}")
    return obj[key]


def parse_route(raw: dict[str, Any], defaults: dict[str, Any]) -> Route:
    rid = _require(raw, "id", "route")
    where = f"route {rid}"
    tape = _require(raw, "tape", where)
    seed = _require(raw, "seed_sram", where)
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
    )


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


def replay_route(route: Route, rom_bytes: bytes, *, artifacts: Path | None = None,
                 trace: bool = False, guard_env: dict[str, str] | None = None) -> dict[str, Any]:
    """Run one route on one cartridge and return the raw observations (no baseline)."""
    import lakesnes_gauntlet as lg  # lazy: compiles/loads the C shim

    t0 = time.monotonic()
    out: dict[str, Any] = dict(route=route.id, rom_sha256=_sha(rom_bytes), frames=route.frames)
    tape = load_tape(route)
    seed = route.seed_path.read_bytes()
    out["seed_sha256"] = _sha(seed)
    if route.seed_sha256 and out["seed_sha256"] != route.seed_sha256:
        raise RouteRefused(f"seed {route.seed_path} sha256 {out['seed_sha256']} != {route.seed_sha256}")
    try:
        with _GuardEnv(guard_env or {}):
            rt = lg.LakeSnesRuntime(rom_bytes)
    except ValueError as error:  # gameplay_cartridge guard
        raise RouteRefused(f"cartridge guard refused {out['rom_sha256'][:12]}: {error}") from error
    tracker = CheckpointTracker(route.checkpoints)
    lag = LagRecorder()
    events: list[dict[str, Any]] = []
    trace_rows: list[dict[str, Any]] = []
    try:
        if not rt.load_sram(seed):
            raise RouteRefused("emulator rejected seed SRAM")
        rt.reset(hard=True)
        ctx = rt._check_open()
        lib = rt.lib
        read8 = lib.gauntlet_read_wram8
        stats = lg.GauntletFrameStats()
        run_frame = lib.gauntlet_run_frame

        def read(name: str) -> int:
            addr, width = FIELDS[name]
            v = read8(ctx, addr)
            if width == 2:
                v |= read8(ctx, addr + 1) << 8
            return int(v)

        frame = 0
        last_key = None
        game_over_seen = False
        for buttons, count in tape:
            rt.set_buttons(buttons)
            for _ in range(count):
                run_frame(ctx, C.byref(stats))
                module = read8(ctx, 0x7E0010)
                key = location_key(module, read8(ctx, 0x7E001B),
                                   read8(ctx, 0x7E00A0) | (read8(ctx, 0x7E00A1) << 8), read8(ctx, 0x7E008A))
                lag.record(frame, key, read8(ctx, 0x7E001A))
                if trace and key != last_key:
                    trace_rows.append(dict(frame=frame, location=key, **{n: read(n) for n in TRACE_FIELDS}))
                last_key = key
                if module == GAME_OVER_MODULE and not game_over_seen:
                    game_over_seen = True
                    events.append(dict(frame=frame, event="game_over", location=key))
                frame += 1
                if tracker.window_open(frame):
                    before = {r["name"] for r in tracker.results}
                    tracker.observe(frame, read)
                    for r in tracker.results:
                        if r["name"] not in before and r["status"] == "fail" and artifacts is not None:
                            artifacts.mkdir(parents=True, exist_ok=True)
                            rt.save_screenshot(artifacts / f"{route.id}_{r['name']}_fail.png", scale=1)
            if buttons:
                rt.set_buttons("")
        rt.frames_run += frame
        out["checkpoints"] = tracker.finish(frame, read)
        out["end_state"] = {n: read(n) for n in TRACE_FIELDS}
        sram = rt.read_sram()
        if artifacts is not None:
            artifacts.mkdir(parents=True, exist_ok=True)
            rt.save_screenshot(artifacts / f"{route.id}_end.png", scale=1)
            (artifacts / f"{route.id}_end.srm").write_bytes(sram)
    finally:
        rt.close()
    out["sram_sha256"] = _sha(sram)
    out["sram_hash_match"] = (out["sram_sha256"] == route.final_sram_sha256) if route.final_sram_sha256 else None
    if route.final_slot is not None and route.final_expect:
        out["final"] = check_save_fields(sram, route.final_slot, route.final_expect)
    if route.reopen_slot is not None:
        out["reopen"] = _reopen(lg, rom_bytes, sram, route, guard_env or {})
    out["events"] = events
    out["lag_record"] = dict(frames=lag.frames, sequence=lag.sequence, lag_runs=lag.lag_runs,
                             total_lag=lag.profiler.total_lag_frames, max_streak=lag.profiler.max_lag_streak)
    if trace:
        out["trace"] = trace_rows
    out["wall_seconds"] = round(time.monotonic() - t0, 1)
    return out


def _reopen(lg: Any, rom_bytes: bytes, sram: bytes, route: Route, guard_env: dict[str, str]) -> dict[str, Any]:
    with _GuardEnv(guard_env):
        rt = lg.LakeSnesRuntime(rom_bytes)
    try:
        rt.load_sram(sram)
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
        reasons.append("cold reopen")
    return ("fail" if reasons else "pass"), reasons


def evaluate(route: Route, raw: dict[str, Any], baseline: dict[str, Any] | None, *, pct: float,
             abs_frames: float, update: bool, baseline_dir: Path) -> dict[str, Any]:
    status, reasons = semantic_status(raw)
    result = dict(route=route.id, title=route.title, status=status, reasons=reasons,
                  rom_sha256=raw["rom_sha256"], wall_seconds=raw["wall_seconds"],
                  expected_runtime_s=route.expected_runtime_s, checkpoints=raw["checkpoints"],
                  final=raw.get("final"), reopen=raw.get("reopen"), events=raw["events"],
                  info=dict(sram_sha256=raw["sram_sha256"], sram_hash_match=raw["sram_hash_match"],
                            end_state=raw["end_state"], total_lag=raw["lag_record"]["total_lag"],
                            max_lag_streak=raw["lag_record"]["max_streak"]))
    if "trace" in raw:
        result["trace"] = raw["trace"]
    if baseline is not None and baseline.get("schema") == BASELINE_SCHEMA:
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


def _worker(args: tuple) -> dict[str, Any]:
    (route, rom_path, use_earned, artifacts, trace, pct, abs_frames, update, baseline_dir) = args
    t0 = time.monotonic()
    try:
        if use_earned:
            if route.earned_rom is None:
                raise RouteRefused("route has no earned_rom")
            rom_bytes = route.earned_rom.read_bytes()
            if route.earned_rom_sha256 and _sha(rom_bytes) != route.earned_rom_sha256:
                raise RouteRefused(f"earned ROM {route.earned_rom} sha256 changed")
            guard_env = route.earned_guard_env
        else:
            rom_bytes = Path(rom_path).read_bytes()
            guard_env = {}
        raw = replay_route(route, rom_bytes, artifacts=artifacts, trace=trace, guard_env=guard_env)
        bpath = baseline_path(baseline_dir, route.id)
        baseline = json.loads(bpath.read_text()) if bpath.is_file() and not update else None
        return evaluate(route, raw, baseline, pct=pct, abs_frames=abs_frames, update=update,
                        baseline_dir=baseline_dir)
    except (RouteRefused, FileNotFoundError, KeyError) as error:
        return dict(route=route.id, title=route.title, status="refused", reasons=[str(error)],
                    wall_seconds=round(time.monotonic() - t0, 1), expected_runtime_s=route.expected_runtime_s)
    except Exception as error:  # noqa: BLE001 - report emulator/driver failures per route
        return dict(route=route.id, title=route.title, status="error", reasons=[f"{type(error).__name__}: {error}"],
                    wall_seconds=round(time.monotonic() - t0, 1), expected_runtime_s=route.expected_runtime_s)


def exit_code(results: list[dict[str, Any]]) -> int:
    statuses = {r["status"] for r in results}
    if statuses & {"refused", "error"}:
        return 2
    if statuses & {"fail", "lag_regression"}:
        return 1
    return 0


def format_text(results: list[dict[str, Any]], rom_label: str) -> str:
    lines = [f"route_gate on {rom_label}"]
    for r in results:
        exp = r.get("expected_runtime_s")
        lines.append(f"- {r['route']}: {r['status'].upper()}  ({r.get('wall_seconds')}s"
                     + (f", expected ~{exp}s)" if exp else ")"))
        for c in r.get("checkpoints") or []:
            if c["status"] == "pass":
                lines.append(f"    ok   {c['name']} f{c['frame']} (matched f{c['matched_frame']}, d{c['delta']:+d})")
            else:
                lines.append(f"    FAIL {c['name']} f{c['frame']} mismatch={json.dumps(c.get('mismatch') or c.get('reason'))}")
        for label in ("final", "reopen"):
            if r.get(label):
                lines.append(f"    {label}: {r[label]['status']} {json.dumps(r[label].get('mismatch') or {})}")
        info = r.get("info")
        if info:
            lines.append(f"    info: sram={info['sram_sha256'][:8]} hash_match={info['sram_hash_match']} "
                         f"total_lag={info['total_lag']} max_streak={info['max_lag_streak']}")
        for e in r.get("events") or []:
            lines.append(f"    event: {e}")
        lag = r.get("lag")
        if lag:
            d = lag["divergence"]
            if d:
                lines.append(f"    location sequence diverged at f{d['frame']}: baseline={d['baseline']} candidate={d['current']}")
            lines.append(f"    lag total {lag['total_lag']['baseline']} -> {lag['total_lag']['current']}"
                         + (f" (compared until f{lag['compared_until']})" if lag["compared_until"] is not None else ""))
            changed = [row for row in lag["rows"] if row["status"] == "ok" and any(row["deltas"].values())]
            for row in lag["regressions"] + changed[:8]:
                lines.append(f"    lag {row['status']:9s} {row['location']}: base={row['baseline']} cur={row['current']}")
        elif r["status"] not in ("refused", "error"):
            lines.append("    lag: no baseline")
        if r.get("baseline_written"):
            lines.append(f"    baseline written: {r['baseline_written']}")
        for reason in r.get("reasons") or []:
            lines.append(f"    reason: {reason}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", required=True,
                    help="candidate .sfc, or 'earned' to replay each route on its own earned cartridge")
    ap.add_argument("--routes", type=Path, default=DEFAULT_REGISTRY, help="route registry JSON")
    ap.add_argument("--only", default="", help="comma-separated route ids (default: all non-optional)")
    ap.add_argument("--include-optional", action="store_true", help="also run routes marked optional")
    ap.add_argument("--update-baseline", action="store_true",
                    help="write lag_<route>.json for routes that pass semantically")
    ap.add_argument("--baseline-dir", type=Path, default=None, help="default: registry directory")
    ap.add_argument("--json", type=Path, default=None, help="write the full report here ('-' = stdout)")
    ap.add_argument("--jobs", type=int, default=1, help="routes replayed in parallel processes")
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
        routes = [r for r in routes if args.include_optional or not r.optional]
    use_earned = args.rom == "earned"
    if not use_earned and not Path(args.rom).is_file():
        print(f"route_gate: no ROM at {args.rom}", file=sys.stderr)
        return 2
    baseline_dir = args.baseline_dir or args.routes.parent
    jobs = [(r, None if use_earned else str(Path(args.rom).resolve()), use_earned, args.artifacts, args.trace,
             args.lag_pct, args.lag_abs, args.update_baseline, baseline_dir) for r in routes]
    if args.jobs > 1 and len(jobs) > 1:
        with futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(_worker, jobs))
    else:
        results = [_worker(j) for j in jobs]
    rom_label = "earned cartridges" if use_earned else f"{args.rom} ({_sha(Path(args.rom).read_bytes())[:12]})"
    report = dict(schema="oos.route-gate.report.v1", rom=args.rom, rom_label=rom_label,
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


if __name__ == "__main__":
    sys.exit(main())
