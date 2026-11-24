"""Search private emulator branches for a controller-only recovery sequence."""
from __future__ import annotations

import heapq
import math
import time
from pathlib import Path

from campaign_motor import DIRECTIONS, distance, matches_scope, settled, snapshot, validate_goal
from lakesnes_gauntlet import LakeSnesRuntime, PLAYABLE_MODULES


# Core/tables.asm: underworld, overworld and special-overworld loaders,
# spotlight close/open, and underworld falling entrance.
SCENE_LOAD_MODULES = (0x06, 0x08, 0x0A, 0x0F, 0x10, 0x11)
# A house exit can run a spotlight, asset load, and scripted walk.
MAX_TRANSITION_RELEASE = 240


def scene(observed: dict) -> tuple[int, int]:
    indoors = observed["indoors"]
    return indoors, observed["room" if indoors else "area"]


def plan(runtime, goal: dict, *, lakesnes_dir: Path | None = None,
         max_branches: int = 24, max_frames: int = 768, timeout: float = 2.0,
         max_checkpoint_bytes: int = 8 * 1024 * 1024, min_progress: int = 24) -> dict:
    """Return a replayable plan based on a separately restored same-ROM emulator.

    Time is cooperative and checked between small native frame batches. Branch
    inputs and expected settled poses can be replayed on the original session.
    """
    validate_goal(goal)
    for value, upper in ((max_branches, 128), (max_frames, 8192),
                         (max_checkpoint_bytes, 32 * 1024 * 1024), (min_progress, 512)):
        if type(value) is not int or not 1 <= value <= upper:
            raise ValueError("Search budget or progress threshold is outside its allowed range")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 10:
        raise ValueError("Search timeout must be positive and at most ten seconds")
    deadline = time.monotonic() + timeout
    origin = snapshot(runtime)
    transition = goal["kind"] == "transition"
    destination = goal["destination"] if transition else {}
    if transition and not ("area" in destination or "room" in destination):
        raise ValueError("Search requires a specific destination area or room")
    tolerance = goal.get("tolerance", 6)
    starting_distance = distance(origin["x"], origin["y"], goal)
    evidence = {"origin": origin, "branches": 0, "frames": 0, "peak_checkpoint_bytes": 0,
                "rom_sha256": runtime.rom_sha256}

    def result(status, reason, path=(), observed=None):
        return {"status": status, "inputs": list(path),
                "evidence": {**evidence, "reason": reason, "end": observed}}

    if (not settled(origin) or not matches_scope(origin, goal.get("scope", {}))
            or transition and matches_scope(origin, destination)
            or not transition and starting_distance <= tolerance):
        return result("ineligible", "start_or_goal_already_settled")
    state = runtime.save_state()
    if len(state) > max_checkpoint_bytes:
        return result("exhausted", "checkpoint_budget")

    best = None
    retained = len(state)
    evidence["peak_checkpoint_bytes"] = retained
    frontier = [(starting_distance, 0, state, ())]
    del state
    visited = {(origin["x"] // 8, origin["y"] // 8)}
    reason = "frontier_exhausted"

    def budget():
        return (time.monotonic() < deadline and max_frames - evidence["frames"] >= 2)

    with LakeSnesRuntime(runtime.rom_bytes, lakesnes_dir=lakesnes_dir) as private:
        if private is runtime or private.rom_sha256 != runtime.rom_sha256:
            raise ValueError("Search requires an independent same-ROM emulator")
        first = True
        while frontier and budget() and evidence["branches"] < max_branches:
            _, _, checkpoint, prefix = heapq.heappop(frontier)
            for hold in (24, 40):
                for direction in DIRECTIONS:
                    if evidence["branches"] >= max_branches or not budget():
                        break
                    private.load_state(checkpoint)
                    if first:
                        if snapshot(private) != origin:
                            raise ValueError("Private restore did not reproduce the live pose")
                        first = False
                    evidence["branches"] += 1
                    after, release = trial(private, direction, hold, scene(origin), destination,
                                           evidence, max_frames, deadline)
                    if after is None:
                        continue
                    action = {"action": direction, "hold_frames": hold,
                              "release_frames": release, "expected": after}
                    path = (*prefix, action)
                    remaining = distance(after["x"], after["y"], goal)
                    if (destination and matches_scope(after, destination) and scene(after) != scene(origin)
                            or not transition and remaining <= tolerance):
                        return result("reached", "observed_goal", path, after)
                    cell = after["x"] // 8, after["y"] // 8
                    if cell in visited:
                        continue
                    gain = starting_distance - remaining
                    if gain >= min_progress and (best is None or gain > best[0]):
                        best = gain, path, after
                    # Keep detours even when a step initially moves away from the goal.
                    if retained + len(checkpoint) > max_checkpoint_bytes:
                        reason = "checkpoint_budget"
                        continue
                    saved = private.save_state()
                    if retained + len(saved) <= max_checkpoint_bytes:
                        retained += len(saved)
                        evidence["peak_checkpoint_bytes"] = max(evidence["peak_checkpoint_bytes"], retained)
                        heapq.heappush(frontier, (remaining + 6 * len(path), evidence["branches"],
                                                 saved, path))
                        visited.add(cell)
                    del saved
            retained -= len(checkpoint)
            del checkpoint
    if time.monotonic() >= deadline:
        reason = "time_budget"
    elif max_frames - evidence["frames"] < 2:
        reason = "frame_budget"
    elif evidence["branches"] >= max_branches:
        reason = "branch_budget"
    if best is not None:
        _, path, after = best
        return result("progress", reason, path, after)
    return result("exhausted", reason)


def trial(private, direction, hold, source, destination, evidence, max_frames, deadline):
    """Apply one complete input, pruning unsafe or unrequested observations."""
    allowed_modules = PLAYABLE_MODULES + SCENE_LOAD_MODULES if destination else PLAYABLE_MODULES
    after = None
    release = 0
    for button, limit in ((direction.upper(), hold), ("", MAX_TRANSITION_RELEASE if destination else 2)):
        if not button and after is not None and settled(after):
            limit = 2
        for offset in range(0, limit, 2):
            frames = min(2, limit - offset)
            if evidence["frames"] + frames > max_frames or time.monotonic() >= deadline:
                return None, 0
            private.step(frames, button)
            evidence["frames"] += frames
            after = snapshot(private)
            if after["msg_sub"] or after["module"] not in allowed_modules:
                return None, 0
            if scene(after) != source:
                if not destination or settled(after) and not matches_scope(after, destination):
                    return None, 0
            if not button:
                release += frames
                if settled(after):
                    break
    if not settled(after):
        return None, 0
    return after, release
