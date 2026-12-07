#!/usr/bin/env python3
"""Boss combat lab: lookahead fight bot, phase coverage and fight video on LakeSnes.

campaign_encounter.py makes one read-only decision at a time against small
enemies and leaves bosses to dedicated tactics. This harness is that layer for
testing. Each decision is tried on a second runtime restored from the live
state, and the best candidate is applied to the live runtime. It is a test
harness, not a player model. Use it to show that a fight can be cleared, that
every designed phase actually happens, and how much damage a greedy player
takes.

A profile (Scripts/QA/combat_profiles/<id>.json) names the arena, the boss
sprite, which subtypes are the body, parts and projectiles, the body action
names and the phases a clear must pass through. A seed is a LakeSnes state
(.lssf) parked outside the arena door. Its provenance belongs in the profile.

  combat_lab.py profiles
  combat_lab.py fight --profile d1_manhandla --rom R.sfc --out DIR [--video]
  combat_lab.py batch --profile d1_manhandla --rom R.sfc --out DIR \
      --hearts 3,5 --delays 0,17

Outputs go to --out, which must be outside the repository: result.json,
trace.json, one PNG per phase the first time it appears, contact.png and,
with --video, fight.mp4. The video is silent (the LakeSnes shim exposes no
audio).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Callable, Iterable

QA_DIR = Path(__file__).resolve().parent
REPO_ROOT = QA_DIR.parents[1]

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard
PROFILE_DIR = QA_DIR / "combat_profiles"
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

SCHEMA_PROFILE = "oos.combat_profile.v1"
SCHEMA_RESULT = "oos.combat_result.v1"
DIRECTIONS = ("UP", "DOWN", "LEFT", "RIGHT")
FACE_VECTOR = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}
FRAME_W, FRAME_H = 256, 224

# WRAM ($7E) addresses from Core/ram.asm / Core/sram.asm.
LINK_X, LINK_Y, LINK_FACE = 0x0022, 0x0020, 0x002F
MODULE, SUBMODULE, ROOM = 0x0010, 0x0011, 0x00A0
SPR_ACTION, SPR_HEALTH, SPR_TIMER_D = 0x0D80, 0x0E50, 0x0EE0
HP, MAX_HP = 0xF36D, 0xF36C

WIN = 100_000
DEAD = -90_000
LEFT_ROOM = -80_000


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------

def _int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return int(value, 0)
    raise ValueError(f"{field} must be an integer or hex string")


def validate_profile(raw: dict) -> dict:
    """Return a normalized profile or raise ValueError naming the bad field."""
    if raw.get("schema") != SCHEMA_PROFILE:
        raise ValueError(f"profile schema must be {SCHEMA_PROFILE}")
    out: dict[str, Any] = {"schema": SCHEMA_PROFILE}
    for key in ("id", "title"):
        if not isinstance(raw.get(key), str) or not raw[key]:
            raise ValueError(f"profile.{key} is required")
        out[key] = raw[key]
    out["room"] = _int(raw.get("room"), "room")
    out["sprite"] = _int(raw.get("sprite"), "sprite")
    roles = raw.get("roles") or {}
    out["roles"] = {}
    for role in ("body", "part", "projectile"):
        values = roles.get(role, [])
        if not isinstance(values, list):
            raise ValueError(f"roles.{role} must be a list of subtypes")
        out["roles"][role] = {_int(v, f"roles.{role}") for v in values}
    if not out["roles"]["body"]:
        raise ValueError("roles.body needs at least one subtype")
    overlap = [a for a, b in itertools.combinations(out["roles"].values(), 2) if a & b]
    if overlap:
        raise ValueError("a subtype may belong to only one role")
    names = raw.get("actions") or {}
    out["actions"] = {_int(k, "actions"): str(v) for k, v in names.items()}
    out["vulnerable"] = {_int(v, "vulnerable") for v in raw.get("vulnerable", [])}
    for key in ("required_phases",):
        values = raw.get(key, [])
        unknown = [v for v in values if v not in out["actions"].values()]
        if unknown:
            raise ValueError(f"{key} names unknown actions: {unknown}")
        out[key] = list(values)
    out["require_projectiles"] = bool(raw.get("require_projectiles", False))
    hp = raw.get("hp") or {}
    out["hp"] = {"body": _int(hp.get("body", 0), "hp.body"), "part": _int(hp.get("part", 0), "hp.part")}
    out["parts"] = _int(raw.get("parts", 0), "parts")
    win = raw.get("win") or {}
    out["win"] = {"addr": _int(win.get("addr"), "win.addr"), "mask": _int(win.get("mask"), "win.mask")}
    entry = raw.get("entry") or {}
    button = str(entry.get("button", "")).upper()
    if button not in DIRECTIONS:
        raise ValueError("entry.button must be UP, DOWN, LEFT or RIGHT")
    out["entry"] = {
        "button": button,
        "max_frames": _int(entry.get("max_frames", 600), "entry.max_frames"),
        "settle": _int(entry.get("settle", 90), "entry.settle"),
    }
    out["reward_sprites"] = {_int(v, "reward_sprites") for v in raw.get("reward_sprites", [])}
    out["attack"] = str(raw.get("attack", "B")).upper()
    out["seed"] = raw.get("seed")
    out["seed_provenance"] = raw.get("seed_provenance", "unknown")
    out["notes"] = raw.get("notes", "")
    return out


def profile_path(name: str) -> Path:
    path = Path(name)
    if path.suffix == ".json" and path.exists():
        return path
    return PROFILE_DIR / f"{name}.json"


def load_profile(name: str) -> dict:
    return validate_profile(json.loads(profile_path(name).read_text()))


def list_profiles() -> list[dict]:
    return [load_profile(str(path)) for path in sorted(PROFILE_DIR.glob("*.json"))]


# ---------------------------------------------------------------------------
# Observation and scoring (pure; unit-tested without an emulator)
# ---------------------------------------------------------------------------

def observe(rt, profile: dict) -> dict:
    r8 = lambda a: rt.u8(0x7E0000 + a)
    r16 = lambda a: rt.u16(0x7E0000 + a)
    boss, others = [], []
    for s in rt.list_active_sprites():
        if s["type"] == profile["sprite"]:
            n = s["slot"]
            boss.append({**s, "action": r8(SPR_ACTION + n), "hp": r8(SPR_HEALTH + n),
                         "timer": r8(SPR_TIMER_D + n)})
        else:
            others.append(s)
    win = profile["win"]
    return {
        "hp": r8(HP), "max_hp": r8(MAX_HP), "module": r8(MODULE), "sub": r8(SUBMODULE),
        "room": r16(ROOM), "x": r16(LINK_X), "y": r16(LINK_Y), "face": r8(LINK_FACE),
        "won": bool(rt.u8(win["addr"]) & win["mask"]),
        "boss": boss, "others": others,
    }


def roles(obs: dict, profile: dict) -> dict:
    live = [s for s in obs["boss"] if s["state"] == 9]
    pick = lambda role: [s for s in live if s["subtype"] in profile["roles"][role]]
    body = pick("body")
    return {"body": body[0] if body else None, "parts": pick("part"), "projectiles": pick("projectile"),
            "rewards": [s for s in obs["others"] if s["type"] in profile["reward_sprites"]]}


def phase_name(obs: dict, profile: dict) -> str:
    any_body = [s for s in obs["boss"] if s["subtype"] in profile["roles"]["body"]]
    if not any_body:
        return "defeated"
    body = any_body[0]
    if body["state"] != 9:
        return "dying"
    return profile["actions"].get(body["action"], f"action_{body['action']:02X}")


def _center(s: dict) -> tuple[int, int]:
    return s["x"] + 8, s["y"] + 8


def evaluate(obs: dict, profile: dict) -> float:
    """Score a post-candidate observation. Higher is better for Link."""
    if obs["won"]:
        return WIN
    if not obs["hp"] or obs["module"] == 0x12:
        return DEAD
    if obs["room"] != profile["room"]:
        return LEFT_ROOM
    r = roles(obs, profile)
    hp = obs["hp"]
    lx, ly = obs["x"] + 8, obs["y"] + 16
    if r["body"] is None:
        # Fight over: walk to the prize.
        if r["rewards"]:
            rx, ry = _center(r["rewards"][0])
            return 8000 + hp - abs(rx - lx) - abs(ry - ly)
        return 7000 + hp
    body, parts = r["body"], r["parts"]
    part_damage = profile["parts"] * profile["hp"]["part"] - sum(p["hp"] for p in parts)
    body_damage = profile["hp"]["body"] - body["hp"]
    score = hp * 5 + part_damage * 24 + body_damage * 25 + (40 if not parts else 0)

    targets = parts or [body]
    face = DIRECTIONS[(obs["face"] // 2) & 3]
    fx, fy = FACE_VECTOR[face]

    def aim(tx: int, ty: int, s: dict) -> int:
        sx, sy = s["x"] + 8, s["y"] + 6
        return max(abs(sx - tx) - 7, 0) + max(abs(sy - ty) - 8, 0)

    facing = min(aim(lx + fx * 16, ly + fy * 17, s) for s in targets)
    best = min(aim(lx + a * 16, ly + b * 17, s) for s in targets for a, b in FACE_VECTOR.values())
    score -= best * 0.65 + facing * 0.23
    for p in r["projectiles"]:
        px, py = _center(p)
        score -= max(0, 14 - abs(px - lx) - abs(py - ly)) * 0.45
    if not parts and body["action"] not in profile["vulnerable"]:
        # Guarded or charging: keep clear of the body like a player would.
        bx, by = _center(body)
        score -= max(0, 44 - abs(bx - lx) - abs(by - ly)) * 2.5
    else:
        weight = 9
        score -= max(0, weight - min(abs(s["x"] + 8 - lx) + abs(s["y"] + 8 - ly) for s in targets)) * 0.6
    return score


def candidate_moves(attack: str = "B") -> list[tuple[tuple[str, int], ...]]:
    moves: list[tuple[tuple[str, int], ...]] = [(("", 12),), ((attack, 3), ("", 15))]
    for d in DIRECTIONS:
        for length in (5, 12, 22):
            moves.append(((d, length),))
        moves.append(((d, 3), (attack, 3), ("", 11)))
        moves.append(((d, 9), (attack, 3), ("", 11)))
    return moves


class Tracker:
    """Accumulate phase coverage, damage and events from successive observations."""

    def __init__(self, profile: dict):
        self.profile = profile
        self.frame = 0
        self.phases: dict[str, dict] = {}
        self.order: list[str] = []
        self.last_phase: str | None = None
        self.last_hp: int | None = None
        self.damage = 0
        self.hits_landed = 0
        self.parts_killed = 0
        self.projectile_spawns = 0
        self.max_projectiles = 0
        self._projectile_slots: set[int] = set()
        self._body_hp: int | None = None
        self._parts: int | None = None
        self.overflow_frames = 0
        self.time_over_frames = 0
        self.lag_frames = 0

    def add_stats(self, stats: Iterable[Any]) -> None:
        for s in stats:
            self.overflow_frames += int(bool(getattr(s, "range_over", 0)))
            self.time_over_frames += int(bool(getattr(s, "time_over", 0)))
            self.lag_frames += int(bool(getattr(s, "lag_frame", 0)))

    def update(self, obs: dict, frames: int) -> str:
        phase = phase_name(obs, self.profile)
        entry = self.phases.get(phase)
        if entry is None:
            entry = self.phases[phase] = {"first_frame": self.frame, "frames": 0, "damage_taken": 0}
        if phase != self.last_phase:
            self.order.append(phase)
        # Attribute the frames just run to the phase they ended in.
        entry["frames"] += frames
        if self.last_hp is not None and obs["hp"] < self.last_hp:
            lost = self.last_hp - obs["hp"]
            self.damage += lost
            entry["damage_taken"] += lost
        self.last_hp = obs["hp"]
        r = roles(obs, self.profile)
        if r["body"] is not None:
            if self._body_hp is not None and r["body"]["hp"] < self._body_hp:
                self.hits_landed += 1
            self._body_hp = r["body"]["hp"]
        elif self._body_hp:
            self.hits_landed += 1
            self._body_hp = 0
        parts = len(r["parts"])
        if self._parts is not None and parts < self._parts:
            self.parts_killed += self._parts - parts
        self._parts = parts
        slots = {p["slot"] for p in r["projectiles"]}
        self.projectile_spawns += len(slots - self._projectile_slots)
        self._projectile_slots = slots
        self.max_projectiles = max(self.max_projectiles, len(slots))
        self.frame += frames
        self.last_phase = phase
        return phase

    def missing(self) -> list[str]:
        missing = [p for p in self.profile["required_phases"] if p not in self.phases]
        if self.profile["require_projectiles"] and not self.projectile_spawns:
            missing.append("projectiles")
        return missing

    def summary(self) -> dict:
        return {
            "phase_order": self.order,
            "phases": self.phases,
            "missing_required": self.missing(),
            "damage_taken": self.damage,
            "hits_landed": self.hits_landed,
            "parts_killed": self.parts_killed,
            "projectile_spawns": self.projectile_spawns,
            "max_projectiles": self.max_projectiles,
            "sprite_overflow_frames": self.overflow_frames,
            "time_over_frames": self.time_over_frames,
            "lag_frames": self.lag_frames,
        }


# ---------------------------------------------------------------------------
# Video
# ---------------------------------------------------------------------------

def ffmpeg_command(out: Path, *, fps: int = 60, scale: int = 3) -> list[str]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found on PATH")
    return [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo",
            "-pix_fmt", "rgba", "-s", f"{FRAME_W}x{FRAME_H}", "-r", str(fps), "-i", "-",
            "-vf", f"scale={FRAME_W * scale}:{FRAME_H * scale}:flags=neighbor",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out)]


class VideoWriter:
    def __init__(self, out: Path, *, fps: int = 60, scale: int = 3):
        self.out = out
        self.frames = 0
        self.proc = subprocess.Popen(ffmpeg_command(out, fps=fps, scale=scale), stdin=subprocess.PIPE)

    def __call__(self, rgba: bytes) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(rgba)
        self.frames += 1

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        if self.proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed writing {self.out}")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def assert_outside_repo(path: Path) -> Path:
    resolved = path.resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        raise ValueError(f"--out must be outside the repository: {resolved}")
    return resolved


def apply(rt, sequence, *, tracker: Tracker | None = None,
          sink: Callable[[bytes], None] | None = None) -> int:
    """Run (button, frames) pairs. With a sink, step one frame at a time and record."""
    total = 0
    for button, frames in sequence:
        if sink is None:
            stats = rt.step(frames, button)
            if tracker:
                tracker.add_stats(stats)
        else:
            for _ in range(frames):
                stats = rt.step(1, button)
                if tracker:
                    tracker.add_stats(stats)
                sink(rt.screenshot_rgba())
        total += frames
    return total


def enter_arena(rt, profile: dict, *, sink=None, tracker: Tracker | None = None) -> list[tuple[str, int]]:
    """Walk from the seed through the arena door. Returns the input tape used."""
    tape: list[tuple[str, int]] = []
    entry = profile["entry"]
    spent = 0
    while spent < entry["max_frames"]:
        step = [(entry["button"], 10)]
        apply(rt, step, sink=sink, tracker=tracker)
        tape += step
        spent += 10
        if (rt.u16(0x7E0000 + ROOM) == profile["room"] and rt.u8(0x7E0000 + MODULE) == 7
                and rt.u8(0x7E0000 + SUBMODULE) == 0):
            break
    else:
        raise RuntimeError(f"did not reach room {profile['room']:#05x} from the seed")
    settle = [("", entry["settle"])]
    apply(rt, settle, sink=sink, tracker=tracker)
    return tape + settle


def collect_reward(rt, profile: dict, *, sink=None, max_moves: int = 400) -> list[tuple[str, int]]:
    """After the boss falls, walk to prize sprites until the win bit is set."""
    tape: list[tuple[str, int]] = []
    win = profile["win"]
    for _ in range(max_moves):
        if rt.u8(win["addr"]) & win["mask"] and rt.u8(0x7E0000 + MODULE) == 7:
            break
        obs = observe(rt, profile)
        rewards = roles(obs, profile)["rewards"]
        if obs["module"] != 7 or obs["sub"] != 0 or not rewards:
            step = [("", 8)]
        else:
            t = min(rewards, key=lambda s: abs(s["x"] - obs["x"]) + abs(s["y"] - obs["y"]))
            dx, dy = t["x"] - obs["x"], t["y"] - obs["y"]
            button = ("RIGHT" if dx > 0 else "LEFT") if abs(dx) > abs(dy) else ("DOWN" if dy > 0 else "UP")
            step = [(button, 6)]
        apply(rt, step, sink=sink)
        tape += step
    # Let the crystal fanfare play out on video.
    if sink is not None:
        tail = [("", 120)]
        apply(rt, tail, sink=sink)
        tape += tail
    return tape


def save_contact_sheet(images: list[Path], out: Path, columns: int = 4) -> Path | None:
    if not images:
        return None
    from PIL import Image
    tiles = [Image.open(p).convert("RGB") for p in images]
    w, h = tiles[0].size
    rows = (len(tiles) + columns - 1) // columns
    sheet = Image.new("RGB", (w * min(columns, len(tiles)), h * rows))
    for i, tile in enumerate(tiles):
        sheet.paste(tile, ((i % columns) * w, (i // columns) * h))
    sheet.save(out)
    return out


def run_fight(rom: Path, seed: Path, profile: dict, out: Path, *, hearts: int | None = None,
              delay: int = 0, max_steps: int = 220, video: bool = False,
              log: Callable[[str], None] = print) -> dict:
    from lakesnes_gauntlet import LakeSnesRuntime

    out = assert_outside_repo(out)
    out.mkdir(parents=True, exist_ok=True)
    savestate_guard.require_matching_savestate(seed, rom_path=rom)
    blob, seed_blob = rom.read_bytes(), seed.read_bytes()
    writer = VideoWriter(out / "fight.mp4") if video else None
    tracker = Tracker(profile)
    tape: list[tuple[str, int]] = []
    steps: list[dict] = []
    beats: list[Path] = []
    seen: set[str] = set()
    outcome = "timeout"
    try:
        with LakeSnesRuntime(blob) as live, LakeSnesRuntime(blob) as test:
            live.load_state(seed_blob, state_path=seed)
            if hearts is not None:
                live.w8(0x7E0000 + MAX_HP, hearts * 8)
                live.w8(0x7E0000 + HP, hearts * 8)
            if delay:
                pre = [("", delay)]
                apply(live, pre, sink=writer)
                tape += pre
            tape += enter_arena(live, profile, sink=writer)
            start = observe(live, profile)
            tracker.update(start, 0)
            moves = candidate_moves(profile["attack"])
            for step in range(max_steps):
                state = live.save_state()
                before = observe(live, profile)
                if before["won"] or not before["hp"] or before["room"] != profile["room"]:
                    break
                best = None
                for i, seq in enumerate(moves):
                    savestate_guard.require_matching_savestate_bytes(state, rom_sha256=test.rom_sha256)
                    test.load_state(state)
                    apply(test, seq)
                    score = evaluate(observe(test, profile), profile)
                    if best is None or score > best[0]:
                        best = (score, i, seq)
                assert best is not None
                frames = apply(live, best[2], tracker=tracker, sink=writer)
                tape += list(best[2])
                after = observe(live, profile)
                phase = tracker.update(after, frames)
                if phase not in seen:
                    seen.add(phase)
                    png = out / f"beat-{len(beats):02d}-{phase}.png"
                    live.save_screenshot(png, scale=2)
                    beats.append(png)
                steps.append({"step": step, "input": best[2], "score": best[0], "phase": phase,
                              "hp": after["hp"], "x": after["x"], "y": after["y"],
                              "boss": [(s["subtype"], s["action"], s["hp"], s["state"]) for s in after["boss"]]})
                log(f"{step:3d} {phase:<12} HP {after['hp']:3d} {best[2]}")
                if phase == "defeated":
                    break
            final = observe(live, profile)
            if not final["hp"] or final["module"] == 0x12:
                outcome = "died"
            elif final["room"] != profile["room"]:
                outcome = "left_room"
            elif phase_name(final, profile) in ("defeated", "dying") or final["won"]:
                tape += collect_reward(live, profile, sink=writer)
                final = observe(live, profile)
                outcome = "cleared" if final["won"] else "defeated_no_reward"
                png = out / f"beat-{len(beats):02d}-reward.png"
                live.save_screenshot(png, scale=2)
                beats.append(png)
            final_state = out / "final.lssf"
            final_state.write_bytes(live.save_state())
            savestate_guard.stamp_savestate_sidecar(final_state, rom_path=rom)
    finally:
        if writer:
            writer.close()
    contact = save_contact_sheet(beats, out / "contact.png")
    result = {
        "schema": SCHEMA_RESULT,
        "profile": profile["id"],
        "rom": str(rom), "rom_sha256": _sha256(blob),
        "seed": str(seed), "seed_sha256": _sha256(seed_blob), "seed_provenance": profile["seed_provenance"],
        "hearts": hearts, "delay": delay,
        "outcome": outcome,
        "fight_frames": tracker.frame,
        "fight_seconds": round(tracker.frame / 60.0, 1),
        "steps": len(steps),
        "hp_start": start["hp"], "hp_end": final["hp"],
        "max_hp_end": final["max_hp"],
        **tracker.summary(),
        "beats": [str(b) for b in beats],
        "contact_sheet": str(contact) if contact else None,
        "video": str(out / "fight.mp4") if writer else None,
        "video_frames": writer.frames if writer else 0,
    }
    (out / "trace.json").write_text(json.dumps({"tape": tape, "steps": steps}, indent=1) + "\n")
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def _batch_one(args: tuple) -> dict:
    rom, seed, profile_name, out, hearts, delay, max_steps = args
    profile = load_profile(profile_name)
    try:
        return run_fight(Path(rom), Path(seed), profile, Path(out), hearts=hearts, delay=delay,
                         max_steps=max_steps, log=lambda _line: None)
    except Exception as exc:  # report the run, keep the batch going
        return {"profile": profile["id"], "hearts": hearts, "delay": delay, "outcome": "error",
                "error": f"{type(exc).__name__}: {exc}"}


def format_batch(results: list[dict]) -> str:
    lines = ["| hearts | delay | outcome | fight s | damage | hits | missing phases | overflow frames |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append("| {h} | {d} | {o} | {s} | {dmg} | {hits} | {miss} | {ov} |".format(
            h=r.get("hearts"), d=r.get("delay"), o=r.get("outcome"), s=r.get("fight_seconds", "-"),
            dmg=r.get("damage_taken", "-"), hits=r.get("hits_landed", "-"),
            miss=", ".join(r.get("missing_required", [])) or "none", ov=r.get("sprite_overflow_frames", "-")))
    cleared = sum(1 for r in results if r.get("outcome") == "cleared")
    lines.append("")
    lines.append(f"Cleared {cleared}/{len(results)}. Damage is in 1/8-heart units.")
    return "\n".join(lines) + "\n"


def _ints(text: str | None) -> list[int | None]:
    if not text:
        return [None]
    return [int(v, 0) for v in text.split(",")]


def _seed(args, profile: dict) -> Path:
    seed = args.seed or profile.get("seed")
    if not seed:
        raise SystemExit("no --seed and the profile names none")
    path = Path(os.path.expanduser(seed))
    if not path.is_file():
        raise SystemExit(f"seed not found: {path}")
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("profiles", help="List boss profiles")
    for name in ("fight", "batch"):
        p = sub.add_parser(name)
        p.add_argument("--profile", required=True)
        p.add_argument("--rom", type=Path, required=True)
        p.add_argument("--seed", help="LakeSnes .lssf outside the arena (default: profile seed)")
        p.add_argument("--out", type=Path, required=True)
        p.add_argument("--max-steps", type=int, default=220)
        if name == "fight":
            p.add_argument("--hearts", type=int, help="Override max and current hearts (fixture)")
            p.add_argument("--delay", type=int, default=0, help="Idle frames before entering")
            p.add_argument("--video", action="store_true", help="Write fight.mp4 (silent)")
        else:
            p.add_argument("--hearts", help="Comma list, e.g. 3,5")
            p.add_argument("--delays", default="0", help="Comma list of idle frames, e.g. 0,17")
            p.add_argument("--jobs", type=int, default=1)
    args = ap.parse_args(argv)

    if args.command == "profiles":
        for p in list_profiles():
            print(f"{p['id']:<18} room {p['room']:#05x} sprite {p['sprite']:#04x}  {p['title']}")
        return 0

    profile = load_profile(args.profile)
    seed = _seed(args, profile)
    out = assert_outside_repo(args.out)
    if args.command == "fight":
        result = run_fight(args.rom, seed, profile, out, hearts=args.hearts, delay=args.delay,
                           max_steps=args.max_steps, video=args.video)
        print(json.dumps({k: result[k] for k in ("outcome", "fight_seconds", "damage_taken", "hits_landed",
                                                  "phase_order", "missing_required", "video")}, indent=2))
        return 0 if result["outcome"] == "cleared" and not result["missing_required"] else 1

    jobs = [(str(args.rom), str(seed), args.profile, str(out / f"h{h}-d{d}"), h, d, args.max_steps)
            for h in _ints(args.hearts) for d in _ints(args.delays)]
    if args.jobs > 1:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(_batch_one, jobs))
    else:
        results = [_batch_one(job) for job in jobs]
    out.mkdir(parents=True, exist_ok=True)
    (out / "batch.json").write_text(json.dumps(results, indent=2) + "\n")
    table = format_batch(results)
    (out / "batch.md").write_text(table)
    print(table)
    return 0 if all(r.get("outcome") == "cleared" and not r.get("missing_required") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
