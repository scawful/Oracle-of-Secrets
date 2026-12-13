#!/usr/bin/env python3
"""Monkey fuzz: biased random controller input over LakeSnes start states.

Runs N seeds x M frames of random-but-reproducible input from one or more start
states with every runtime tripwire on (plus the opt-in `stuck` and
`black_screen` softlock rules). The input stream is a pure function of
(seed, frames, GEN_VERSION), so any hit replays exactly from the saved start
state with `--seeds S-S`.

Start state specs (``--state``, repeatable; optional ``NAME=`` prefix):
  PATH.lssf                     LakeSnes state saved on this exact ROM
  boot                          cold boot on a minimal save (no sword)
  sram:PATH                     cold boot slot 1 of a copied .srm
  <boot|sram:PATH>@entrance:0xEE[:0xROOM]
                                then warp through dungeon entrance $EE
  <boot|sram:PATH>@overworld:0xVIA_ROOM[:0xAREA]
                                then load the overworld exit of VIA_ROOM
  library:DIR:0xROOM[:DOOR]     state_library entry saved on this ROM

Each start is prepared once, saved to ``OUT/start_states/NAME.lssf`` and that
file is what every episode (and every printed repro command) loads.

Outputs under ``--out``: ``summary.json`` and per-episode folders holding the
tripwire artifacts (state, WRAM, PC trail, screenshot, report) plus
``hit.json`` with the seed, frame and input tail. Exit 1 on any hit, 2 on setup
errors, 0 when every episode ran clean.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Any, Iterable

QA_DIR = Path(__file__).resolve().parent
REPO_ROOT = QA_DIR.parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

import tripwires as tw  # noqa: E402  (pure Python, no emulator)

DEFAULT_MAIN_CHECKOUT = Path(os.environ.get("OOS_MAIN_CHECKOUT", "/Users/scawful/src/hobby/oracle-of-secrets"))
GEN_VERSION = 1
SUMMARY_SCHEMA = "oracle.monkey-fuzz.v1"

# Mirrors lakesnes_gauntlet.BUTTON_BITS (kept local so input generation and
# its tests need no emulator imports).
BUTTON_BITS: dict[str, int] = {
    "B": 0, "Y": 1, "SELECT": 2, "START": 3, "UP": 4, "DOWN": 5,
    "LEFT": 6, "RIGHT": 7, "A": 8, "X": 9, "L": 10, "R": 11,
}
BIT = {name: 1 << idx for name, idx in BUTTON_BITS.items()}
DIRECTION_MASK = BIT["UP"] | BIT["DOWN"] | BIT["LEFT"] | BIT["RIGHT"]

MODULE_DEATH = 0x12
MODULE_QUIT = 0x17
INPUT_TAIL_FRAMES = 240
PC_BUCKET_SHIFT = 8  # 256-byte code page

# Per-button tap schedule: mean gap (frames), hold range, chance of a long hold,
# long hold range, and an optional follow-up press of the same button (used to
# close the pause menu / map so episodes do not stall inside them).
BUTTON_PROFILE: dict[str, dict[str, Any]] = {
    "B": {"gap": 45, "hold": (2, 10), "long_p": 0.15, "long": (50, 100)},  # sword / spin
    "Y": {"gap": 90, "hold": (3, 24), "long_p": 0.10, "long": (40, 90)},   # item use
    "A": {"gap": 110, "hold": (2, 8), "long_p": 0.05, "long": (30, 60)},   # interact / dash
    "R": {"gap": 500, "hold": (2, 8), "long_p": 0.0, "long": (0, 0)},
    "L": {"gap": 700, "hold": (2, 8), "long_p": 0.0, "long": (0, 0)},
    "X": {"gap": 1800, "hold": (3, 6), "long_p": 0.0, "long": (0, 0), "close": (40, 200, 0.9)},
    "START": {"gap": 1500, "hold": (3, 6), "long_p": 0.0, "long": (0, 0), "close": (30, 240, 0.85)},
    "SELECT": {"gap": 4000, "hold": (3, 6), "long_p": 0.0, "long": (0, 0)},
}
# Direction runs: (weight, choices); durations biased toward short steps with
# occasional long walks.
DIRECTION_CHOICES: list[tuple[float, list[int]]] = [
    (0.12, [0]),
    (0.68, [BIT["UP"], BIT["DOWN"], BIT["LEFT"], BIT["RIGHT"]]),
    (0.20, [BIT["UP"] | BIT["LEFT"], BIT["UP"] | BIT["RIGHT"],
            BIT["DOWN"] | BIT["LEFT"], BIT["DOWN"] | BIT["RIGHT"]]),
]


# --------------------------------------------------------------------------
# Input generation (pure function of seed)
# --------------------------------------------------------------------------

def _rng(seed: int, stream: str) -> random.Random:
    digest = hashlib.sha256(f"oos-monkey-fuzz/v{GEN_VERSION}/{stream}/{int(seed)}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "little"))


def _direction_duration(rng: random.Random) -> int:
    roll = rng.random()
    if roll < 0.55:
        return rng.randint(6, 30)
    if roll < 0.90:
        return rng.randint(30, 90)
    return rng.randint(90, 240)


def generate_inputs(seed: int, frames: int) -> list[int]:
    """Return one 12-bit SNES pad mask per frame; identical for identical args."""
    frames = max(0, int(frames))
    masks = [0] * frames
    drng = _rng(seed, "direction")
    f = 0
    weights = [w for w, _ in DIRECTION_CHOICES]
    while f < frames:
        group = drng.choices(DIRECTION_CHOICES, weights=weights)[0][1]
        mask = drng.choice(group)
        dur = _direction_duration(drng)
        for i in range(f, min(frames, f + dur)):
            masks[i] |= mask
        f += dur

    for name, prof in BUTTON_PROFILE.items():
        brng = _rng(seed, f"button/{name}")
        bit = BIT[name]
        f = int(brng.expovariate(1.0 / prof["gap"]))
        while f < frames:
            if prof["long_p"] and brng.random() < prof["long_p"]:
                hold = brng.randint(*prof["long"])
            else:
                hold = brng.randint(*prof["hold"])
            for i in range(f, min(frames, f + hold)):
                masks[i] |= bit
            end = f + hold
            close = prof.get("close")
            if close and brng.random() < close[2]:
                again = end + brng.randint(close[0], close[1])
                hold2 = brng.randint(*prof["hold"])
                for i in range(again, min(frames, again + hold2)):
                    masks[i] |= bit
                end = again + hold2
            # Always release for >=2 frames so the next press is a new edge.
            f = end + 2 + int(brng.expovariate(1.0 / prof["gap"]))
    return masks


def mask_to_buttons(mask: int) -> list[str]:
    return [name for name, idx in BUTTON_BITS.items() if mask & (1 << idx)]


def input_tail(masks: list[int], end_frame: int, length: int = INPUT_TAIL_FRAMES) -> list[dict[str, Any]]:
    """Run-length encoded input for frames (end_frame-length, end_frame] (1-based frames)."""
    start = max(0, end_frame - length)
    runs: list[dict[str, Any]] = []
    for idx in range(start, min(end_frame, len(masks))):
        m = masks[idx]
        if runs and runs[-1]["mask"] == m:
            runs[-1]["frames"] += 1
        else:
            runs.append({"frame": idx + 1, "frames": 1, "mask": m, "buttons": mask_to_buttons(m)})
    return runs


def parse_seeds(text: str) -> list[int]:
    """`4` -> [0,1,2,3]; `5-7` -> [5,6,7]; `3,9` -> [3,9]; `5-5` -> [5]."""
    text = str(text).strip()
    if re.fullmatch(r"\d+", text):
        count = int(text)
        if count == 0:
            raise ValueError(f"zero seed count in {text!r}")
        return list(range(count))
    seeds: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d+)-(\d+)", part)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if hi < lo:
                raise ValueError(f"bad seed range {part!r}")
            seeds.extend(range(lo, hi + 1))
        elif re.fullmatch(r"\d+", part):
            seeds.append(int(part))
        else:
            raise ValueError(f"bad seed spec {part!r}")
    if not seeds:
        raise ValueError(f"no seeds in {text!r}")
    return seeds


# --------------------------------------------------------------------------
# Hit identity / dedupe (pure)
# --------------------------------------------------------------------------

def hit_location(record: dict[str, Any]) -> str:
    if record.get("indoors"):
        return f"room:0x{int(record.get('room', 0)):03X}"
    return f"area:0x{int(record.get('area', 0)):02X}"


def pc_bucket(pc: int | str | None) -> str:
    if pc is None:
        return "?"
    if isinstance(pc, str):
        pc = int(pc.lstrip("$"), 16) if pc.startswith("$") else int(pc, 0)
    return f"${(int(pc) >> PC_BUCKET_SHIFT) << PC_BUCKET_SHIFT:06X}"


def dedupe_key(record: dict[str, Any]) -> tuple[str, str, str]:
    return (str(record["tripwire"]), hit_location(record), pc_bucket(record.get("pc")))


def dedupe_hits(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group hits by (tripwire, room/area, PC page); first (start, seed) order wins."""
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    for rec in sorted(records, key=lambda r: (str(r.get("start", "")), int(r.get("seed", 0)), int(r.get("frame", 0)))):
        key = dedupe_key(rec)
        grp = groups.get(key)
        if grp is None:
            groups[key] = {
                "tripwire": key[0],
                "location": key[1],
                "pc_bucket": key[2],
                "count": 1,
                "first": rec,
                "occurrences": [{"start": rec.get("start"), "seed": rec.get("seed"), "frame": rec.get("frame")}],
            }
        else:
            grp["count"] += 1
            grp["occurrences"].append({"start": rec.get("start"), "seed": rec.get("seed"), "frame": rec.get("frame")})
    return list(groups.values())


def make_monitor_config(dump_dir: Path | None) -> tw.TripwireConfig:
    return tw.TripwireConfig(dump_dir=dump_dir, enable_stuck=True, enable_black_screen=True)


# --------------------------------------------------------------------------
# ROM + start state preparation
# --------------------------------------------------------------------------

def resolve_default_rom(main_checkout: Path = DEFAULT_MAIN_CHECKOUT) -> Path:
    guard = main_checkout / "Scripts/Agents/rom_guard.py"
    proc = subprocess.run([sys.executable, str(guard), "current"], cwd=str(main_checkout),
                          capture_output=True, text=True)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"rom_guard current failed (rc={proc.returncode}): {proc.stderr.strip()}")
    return Path(proc.stdout.strip().splitlines()[-1])


def check_rom(rom: Path, main_checkout: Path = DEFAULT_MAIN_CHECKOUT) -> None:
    guard = main_checkout / "Scripts/Agents/rom_guard.py"
    if not guard.is_file():
        guard = REPO_ROOT / "Scripts/Agents/rom_guard.py"
    proc = subprocess.run([sys.executable, str(guard), "check", "--rom", str(rom)],
                          cwd=str(guard.parents[2]), capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"rom_guard check failed (rc={proc.returncode}) for {rom}: {proc.stderr.strip()}")


def _int(text: str) -> int:
    return int(text, 0)


def split_state_spec(spec: str) -> tuple[str, str]:
    """`NAME=SPEC` -> (NAME, SPEC); otherwise derive a file-safe name from SPEC."""
    m = re.match(r"^([A-Za-z][A-Za-z0-9_\-]*)=(.+)$", spec)
    if m:
        return m.group(1), m.group(2)
    base = re.sub(r"[^A-Za-z0-9_\-]+", "_", Path(spec).stem if spec.endswith(".lssf") else spec).strip("_")
    return base[-60:] or "start", spec


def prepare_start_state(rt: Any, spec: str, rom_bytes: bytes) -> dict[str, Any]:
    """Drive `rt` to the start described by spec; return metadata (state saved by caller)."""
    if spec.endswith(".lssf") and "@" not in spec:
        state_path = Path(spec)
        savestate_guard.require_matching_savestate(
            state_path,
            rom_sha256=hashlib.sha256(rom_bytes).hexdigest(),
        )
        if hasattr(rt, "load_state_file"):
            rt.load_state_file(state_path)
        else:
            rt.load_state(state_path.read_bytes())
        return {"kind": "lssf", "source": str(state_path.resolve()), "provenance": "unknown"}
    if spec.startswith("library:"):
        import state_library  # noqa: PLC0415
        parts = spec.split(":")
        if len(parts) < 3:
            raise ValueError(f"library spec needs DIR:ROOM: {spec}")
        lib = state_library.StateLibrary(parts[1])
        entry = lib.load_arrival(rt, _int(parts[2]), door=parts[3] if len(parts) > 3 else None, rom_bytes=rom_bytes)
        if entry is None:
            raise ValueError(f"no state_library entry on this ROM for {spec}")
        return {"kind": "library", "entry": entry.get("key"), "provenance": entry.get("provenance")}

    base, _, warp = spec.partition("@")
    meta: dict[str, Any] = {"kind": "boot", "provenance": "fixture"}
    if base == "boot":
        rt.boot_to_playable(use_cache=False, seed_sram=True)
    elif base.startswith("sram:"):
        srm = Path(base[5:]).expanduser()
        sram_bytes = srm.read_bytes()
        if not rt.load_sram(sram_bytes):
            raise RuntimeError(
                f"emulator rejected start SRAM {srm} "
                f"(load_sram returned False, size={len(sram_bytes)})"
            )
        rt.boot_to_playable(use_cache=False, seed_sram=False)
        meta["sram"] = str(srm.resolve())
        meta["sram_sha256"] = hashlib.sha256(sram_bytes).hexdigest()
    else:
        raise ValueError(f"unknown start spec {spec!r}")
    if warp:
        kind, _, rest = warp.partition(":")
        args = [a for a in rest.split(":") if a]
        if kind == "entrance" and args:
            rt.enter_entrance(_int(args[0]), _int(args[1]) if len(args) > 1 else None)
        elif kind == "overworld" and args:
            rt.load_overworld(_int(args[0]), _int(args[1]) if len(args) > 1 else None)
        else:
            raise ValueError(f"unknown warp {warp!r} in {spec!r}")
        meta["warp"] = warp
        meta["provenance"] = "warp"
    return meta


def _load_symbols(rom: Path) -> dict[str, int]:
    import lakesnes_gauntlet as lg  # noqa: PLC0415
    sym = rom.with_suffix(".sym")
    return lg.parse_wla_symbols(sym) if sym.is_file() else {}


def _scene(rt: Any) -> dict[str, int]:
    return {
        "module": rt.u8(tw.WRAM_MODULE),
        "sub": rt.u8(tw.WRAM_SUB),
        "indoors": rt.u8(0x7E001B),
        "room": rt.u16(tw.WRAM_ROOM),
        "area": rt.u8(tw.WRAM_AREA),
        "link_x": rt.u16(tw.WRAM_LINK_X),
        "link_y": rt.u16(tw.WRAM_LINK_Y),
        "hp": rt.u8(tw.SRAM_CUR_HP),
    }


def build_start_states(rom: Path, rom_bytes: bytes, specs: list[str], out_dir: Path) -> list[dict[str, Any]]:
    import lakesnes_gauntlet as lg  # noqa: PLC0415
    starts: list[dict[str, Any]] = []
    sdir = out_dir / "start_states"
    sdir.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    for raw in specs:
        name, spec = split_state_spec(raw)
        while name in seen:
            name += "_"
        seen.add(name)
        with lg.LakeSnesRuntime(rom_bytes, symbols=_load_symbols(rom)) as rt:
            meta = prepare_start_state(rt, spec, rom_bytes)
            blob = rt.save_state()
            scene = _scene(rt)
            shot = sdir / f"{name}.png"
            rt.save_screenshot(shot)
        path = sdir / f"{name}.lssf"
        path.write_bytes(blob)
        rom_sha256 = hashlib.sha256(rom_bytes).hexdigest()
        entry = {
            "name": name,
            "spec": spec,
            "state": str(path.resolve()),
            "state_sha256": hashlib.sha256(blob).hexdigest(),
            "rom_sha256": rom_sha256,
            "screenshot": str(shot.resolve()),
            "scene": scene,
            **meta,
        }
        (sdir / f"{name}.json").write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
        savestate_guard.stamp_savestate_sidecar(path, rom_path=rom, rom_sha256=rom_sha256)
        starts.append(entry)
    return starts


# --------------------------------------------------------------------------
# Episode execution (runs in worker processes)
# --------------------------------------------------------------------------

def repro_command(rom: str, state: str, seed: int, frames: int, out: str) -> str:
    return (f"python3 Scripts/QA/monkey_fuzz.py --rom {rom} --state {state} "
            f"--seeds {seed}-{seed} --frames {frames} --out {out}")


def run_episode(job: dict[str, Any]) -> dict[str, Any]:
    import lakesnes_gauntlet as lg  # noqa: PLC0415

    rom = Path(job["rom"])
    rom_bytes = rom.read_bytes()
    seed = int(job["seed"])
    frames = int(job["frames"])
    ep_dir = Path(job["out"]) / "episodes" / f"{job['start']}_s{seed}"
    ep_dir.mkdir(parents=True, exist_ok=True)
    masks = generate_inputs(seed, frames)
    monitor = tw.TripwireMonitor(make_monitor_config(ep_dir / "tripwire"))
    result: dict[str, Any] = {"start": job["start"], "seed": seed, "frames_requested": frames}
    t0 = time.monotonic()
    state_path = Path(job["state"])
    savestate_guard.require_matching_savestate(state_path, rom_path=rom)
    with lg.LakeSnesRuntime(rom_bytes, symbols=_load_symbols(rom), artifacts_dir=ep_dir, tripwires=monitor) as rt:
        rt.load_state(state_path.read_bytes(), state_path=state_path)
        base_frame = rt.frames_run
        outcome = "clean"
        modules_seen: set[int] = set()
        rooms_seen: set[str] = set()
        ran = 0
        for i, mask in enumerate(masks):
            # step() sets (and afterwards releases) the pad from its buttons
            # argument, so the mask must go through it rather than a raw write.
            rt.current_input_mask = mask
            rt.step(1, mask_to_buttons(mask) or "")
            ran = i + 1
            if monitor.tripped:
                outcome = "hit"
                break
            module = rt.u8(tw.WRAM_MODULE)
            modules_seen.add(module)
            if (i & 31) == 0:
                rooms_seen.add(hit_location({"indoors": rt.u8(0x7E001B), "room": rt.u16(tw.WRAM_ROOM),
                                             "area": rt.u8(tw.WRAM_AREA)}))
            if module == MODULE_DEATH and job.get("on_death", "stop") == "stop":
                outcome = "died"
                break
            if module == MODULE_QUIT:
                outcome = "quit"
                break
        scene = _scene(rt)
        result.update({
            "outcome": outcome,
            "frames_run": ran,
            "seconds": round(time.monotonic() - t0, 2),
            "end_scene": scene,
            "modules_seen": sorted(f"0x{m:02X}" for m in modules_seen),
            "locations_seen": sorted(rooms_seen),
        })
        if monitor.first_hit is not None:
            hit = monitor.first_hit
            frame = hit.frame - base_frame
            details = hit.details
            pc = details.get("bad_pc") or details.get("pc") or details.get("oam_overflow_pc")
            if pc is None:
                pc = f"${rt.cpu_state()['pc']:06X}"
            record = {
                "tripwire": hit.name,
                "reason": hit.reason,
                "start": job["start"],
                "start_state": job["state"],
                "seed": seed,
                "frame": frame,
                "pc": pc,
                "indoors": scene["indoors"],
                "room": scene["room"],
                "area": scene["area"],
                "module": scene["module"],
                "sub": scene["sub"],
                "link_x": scene["link_x"],
                "link_y": scene["link_y"],
                "details": details,
                "artifacts": dict(hit.artifacts),
                "input_tail": input_tail(masks, frame),
                "gen_version": GEN_VERSION,
                "repro": repro_command(job["rom"], job["state"], seed, frames, str(Path(job["out"]) / "repro")),
            }
            record["location"] = hit_location(record)
            (ep_dir / "hit.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
            result["hit"] = record
    return result


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def run(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    t0 = time.monotonic()
    main_checkout = Path(args.main_checkout)
    rom = Path(args.rom).resolve() if args.rom else resolve_default_rom(main_checkout)
    if not rom.is_file():
        raise FileNotFoundError(f"ROM not found: {rom}")
    check_rom(rom, main_checkout)
    rom_bytes = rom.read_bytes()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    seeds = parse_seeds(args.seeds)
    starts = build_start_states(rom, rom_bytes, args.state, out_dir)

    jobs = [
        {"rom": str(rom), "state": s["state"], "start": s["name"], "seed": seed,
         "frames": args.frames, "out": str(out_dir), "on_death": args.on_death}
        for s in starts for seed in seeds
    ]
    results: list[dict[str, Any]] = []
    if args.jobs <= 1 or len(jobs) <= 1:
        for job in jobs:
            results.append(run_episode(job))
            _progress(results[-1], args)
    else:
        with ProcessPoolExecutor(max_workers=args.jobs, mp_context=get_context("spawn")) as pool:
            for res in pool.map(run_episode, jobs):
                results.append(res)
                _progress(res, args)

    hits = [r["hit"] for r in results if "hit" in r]
    cfg = make_monitor_config(None)
    summary = {
        "schema": SUMMARY_SCHEMA,
        "tool": "monkey_fuzz",
        "gen_version": GEN_VERSION,
        "rom": str(rom),
        "rom_sha256": hashlib.sha256(rom_bytes).hexdigest(),
        "frames_per_episode": args.frames,
        "seeds": seeds,
        "on_death": args.on_death,
        "tripwires": "on",
        "tripwire_config": {
            "stuck_frames": cfg.stuck_frames,
            "stuck_min_dir_frames": cfg.stuck_min_dir_frames,
            "black_screen_frames": cfg.black_screen_frames,
            "spc_hang_frames": cfg.spc_hang_frames,
            "max_hp_drop": cfg.max_hp_drop,
        },
        "starts": starts,
        "episodes": [{k: v for k, v in r.items() if k != "hit"} | ({"hit": r["hit"]["tripwire"]} if "hit" in r else {})
                     for r in results],
        "total_frames": sum(r["frames_run"] for r in results),
        "outcomes": {o: sum(1 for r in results if r["outcome"] == o) for o in sorted({r["outcome"] for r in results})},
        "hits": hits,
        "unique_hits": dedupe_hits(hits),
        "wall_seconds": round(time.monotonic() - t0, 1),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary, (1 if hits else 0)


def _progress(res: dict[str, Any], args: argparse.Namespace) -> None:
    if args.json:
        return
    tag = res["outcome"].upper()
    extra = ""
    if "hit" in res:
        h = res["hit"]
        extra = f" {h['tripwire']} @{h['location']} pc={h['pc']} f{h['frame']}"
    print(f"[{tag}] {res['start']} seed={res['seed']} frames={res['frames_run']} ({res['seconds']}s){extra}",
          flush=True)


def format_summary(summary: dict[str, Any]) -> str:
    lines = [
        f"monkey_fuzz rom={summary['rom_sha256'][:12]} episodes={len(summary['episodes'])} "
        f"frames={summary['total_frames']} outcomes={summary['outcomes']} wall={summary['wall_seconds']}s",
        f"hits={len(summary['hits'])} unique={len(summary['unique_hits'])}",
    ]
    for grp in summary["unique_hits"]:
        first = grp["first"]
        lines.append(f"  {grp['tripwire']} {grp['location']} pc~{grp['pc_bucket']} x{grp['count']}: {first['reason']}")
        lines.append(f"    repro: {first['repro']}")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rom", help="ROM to fuzz (default: rom_guard.py current in the main checkout)")
    p.add_argument("--state", action="append", required=True, help="Start state spec (repeatable; see module doc)")
    p.add_argument("--seeds", default="4", help="Seed count (`4` = 0..3), range `5-7`, or list `3,9`")
    p.add_argument("--frames", type=int, default=5000, help="Frames per episode")
    p.add_argument("--jobs", type=int, default=1, help="Parallel worker processes")
    p.add_argument("--out", required=True, help="Output directory")
    p.add_argument("--json", action="store_true", help="Print summary JSON on stdout")
    p.add_argument("--on-death", choices=("stop", "continue"), default="stop",
                   help="End an episode when Link dies (default) or keep fuzzing the game-over flow")
    p.add_argument("--main-checkout", default=str(DEFAULT_MAIN_CHECKOUT),
                   help="Checkout whose rom_guard.py resolves/checks the ROM (read-only)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary, rc = run(args)
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        print(f"monkey_fuzz: setup error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        sys.stdout.write(json.dumps(summary, indent=2) + "\n")
    else:
        sys.stdout.write(format_summary(summary))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
