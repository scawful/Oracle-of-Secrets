"""Continue a fresh cartridge run by replaying the controller from power-on."""
from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image

from campaign_report import capture_path, load_run

START_KIND = "cold_boot_replayed_controller_inputs"


def bound_parent(start):
    record = start["prior_run"]
    path = Path(record["source"]).resolve()
    with path.open("rb") as source:
        contents = source.read(32 * 1024**2 + 1)
    if len(contents) > 32 * 1024**2:
        raise ValueError("Controller replay parent receipt exceeds 32 MiB")
    if len(contents) != record["bytes"] or hashlib.sha256(contents).hexdigest() != record["sha256"]:
        raise ValueError("Controller replay parent receipt changed")
    return path


def require_fresh_inputs(evidence, rom_sha):
    if (not isinstance(evidence, dict) or evidence.get("rom", {}).get("sha256") != rom_sha
            or any(key in evidence for key in ("seed", "first_reload", "first_wram_write"))):
        raise ValueError("Campaign route requires recorded fresh, unmodified runtime inputs")


def chain(path, rom_sha, runtime_sha):
    """Validate each receipt and reject supplied SRAM, states and debug seeds."""
    episodes = []
    visited = set()
    while True:
        path = path.resolve()
        if path in visited or len(visited) >= 256:
            raise ValueError("Invalid campaign controller ancestry")
        visited.add(path)
        run = load_run(path)
        if (run["status"] != "complete" or run["rom"]["sha256"] != rom_sha
                or run.get("runtime_sha256") != runtime_sha):
            raise ValueError("Controller replay requires a completed matching cartridge and runtime")
        require_fresh_inputs(run.get("runtime_inputs"), rom_sha)
        episodes.append((path, run))
        start = run["start"]
        if start["kind"] == "cold_boot_blank_sram":
            break
        if start["kind"] != START_KIND:
            raise ValueError("Campaign play must begin at file select with blank SRAM")
        path = bound_parent(start)
    return list(reversed(episodes))


def replay(runtime, episodes, actions, *, deadline=None):
    """Press recorded buttons; verify the native final picture, pose and clock."""
    import time
    from campaign_play import SRAM_CRYSTALS
    runtime.reset(hard=True)
    for path, run in episodes:
        runtime.step(run["start"]["warmup_frames"])
        for event in run["steps"]:
            if deadline and time.monotonic() >= deadline:
                raise TimeoutError("Cold-boot controller replay reached its time budget")
            control = event["input"]
            button, hold, release = control["button"], control["hold_frames"], control["release_frames"]
            if (button != event["action"] or button not in actions or type(hold) is not int
                    or type(release) is not int or not 1 <= hold <= 600 or not 0 <= release <= 600):
                raise ValueError("Invalid recorded controller timing")
            runtime.step(hold, "" if button == "neutral" else button.upper())
            runtime.step(release)
        tail = run["steps"][-1]["after"] if run["steps"] else run["initial"]
        actual = runtime.probe()
        actual["crystals"] = runtime.u8(SRAM_CRYSTALS)
        if runtime.frames_run != tail["timeline_frame"] or any(
                actual.get(k) != v for k, v in tail["state"].items()):
            raise ValueError("Cold-boot replay diverged from the recorded final frame or pose")
        with Image.open(capture_path(path, tail)) as image:
            if runtime.screenshot_rgba() != image.convert("RGBA").tobytes():
                raise ValueError("Cold-boot replay diverged from the recorded final picture")


class EpisodeClock:
    """Report episode-local frames while the native emulation clock runs continuously."""
    def __init__(self, runtime):
        self.runtime = runtime
        self.start = runtime.frames_run

    @property
    def frames_run(self):
        return self.runtime.frames_run - self.start

    @property
    def frame_observer(self):
        return self.runtime.frame_observer

    @frame_observer.setter
    def frame_observer(self, observer):
        # The native callback passes the underlying runtime. Associate its frames
        # with the local clock used by this episode’s controller journal.
        self.runtime.frame_observer = (None if observer is None else
                                       lambda _, stats, buttons: observer(self, stats, buttons))

    def __getattr__(self, name):
        return getattr(self.runtime, name)
