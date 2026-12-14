"""Run a scene in a private, headless Mesen2 OOS instance.

Ownership rules (AGENTS.md, heavy_lock.py):
  - Takes one heavy-lock slot for this process and releases it in `finally`.
  - Launches its own headless instance with a private profile, socket and ROM copy.
    It never attaches to an existing socket and refuses any name containing
    `oos-rc-play`. Cleanup SIGTERMs only the recorded PID, and only when that PID's
    command line still has --headless and our private ROM path.

Reused helpers (not rewritten):
  - MesenBridge from Scripts/Mesen2/mesen2_client_lib.
  - Tests/native/portal_rod_spawn_return.Fixture: check_owner, paused, block, input.
  - Tests/native/goron97_cart_gate.Route: axis, walk, tap, until, neutral, check
    (borrowed as methods; this class supplies the snap/advance/chunk they call).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from fractions import Fraction
from types import SimpleNamespace

from dataclasses import replace

from . import checkpoints, detectors, ow_pathfind, pathfind, promo
from .scenefile import Scene, SceneError, load_fixture

REPO = Path(__file__).resolve().parents[3]
NATIVE = REPO / "Tests" / "native"
CLIENT = REPO / "Scripts" / "Mesen2"
QA_DIR = REPO / "Scripts" / "QA"

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(QA_DIR)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard
LAUNCHER = REPO / "Scripts" / "Mesen2" / "mesen2_launch_instance.sh"
APP = Path("/Applications/Mesen2 OOS.app")
SETTINGS_TEMPLATES = (
    Path.home() / ".context/projects/oracle-of-secrets/scratchpad/handoffs/quest_collectibles_2026-10-18/spacing/profile/settings.json",
    Path.home() / "Documents/Mesen2/settings.json",
    Path.home() / "Library/Application Support/Mesen2/settings.json",
)
FORBIDDEN = "oos-rc-play"
# Determinism: Mesen fills WRAM/VRAM/ARAM/OAM/CGRAM at power-on from Snes.RamPowerOnState
# (Core/SNES/SnesConsole.cpp InitializeRam -> BaseCartridge::GetRamPowerOnState; the
# shared template says "Random", which made two identical runs end on different WRAM
# hashes in slice 1). EnableRandomPowerOnState randomizes PPU/CPU registers (SnesPpu.cpp).
POWER_ON = {"RamPowerOnState": "AllZeros", "EnableRandomPowerOnState": False}
# Entrance reload pokes, copied from mesen2-oos oracle_cheats.warp_entrance(method="reload").
ENTRANCE, CONTINUE_FLAG, RESPAWN_FLAG, FOLLOWER = 0x7E010E, 0x7E010A, 0x7E04AA, 0x7EF3CC
MENU = 0x7E0200  # Tests/native/quest_collectibles.py: 4 = Items screen while module $0E
EQUIPPED = 0x7E0202
# $2F DIR (Core/ram.asm:154): 0 up, 2 down, 4 left, 6 right.
FACING = {"up": 0, "down": 2, "left": 4, "right": 6}

# The client shim looks for a sibling mesen2-oos checkout; a worktree under
# oracle-of-secrets-worktrees/ has none, so fall back to the usual checkout.
if not os.environ.get("MESEN2_OOS_ROOT") and not (REPO.parent / "mesen2-oos").is_dir():
    os.environ["MESEN2_OOS_ROOT"] = str(Path.home() / "src/hobby/mesen2-oos")
for path in (NATIVE, CLIENT, QA_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
sys.dont_write_bytecode = True
import portal_rod_spawn_return as native  # noqa: E402
import goron97_cart_gate as goron  # noqa: E402
import cpu_profiler as qa_cpu_profiler  # noqa: E402
import item_actions as qa_item_actions  # noqa: E402
import video_pixel_inspector as qa_pixel_inspector  # noqa: E402

require = native.require
SCENE_DEADLINE = 900  # seconds; the Fixture default (120 s) is too short for a take
# Determinism: the first pause after launch lands on a wall-clock-dependent emulated frame
# (5..8 seen live), which shifted every later input by a few frames and changed one take
# frame in 64 between identical runs. Cold boots first step, input-free, to this absolute
# emulated frame, so every scene input lands on the same frame since power-on.
BOOT_ALIGN_FRAME = 60


class SceneFailed(RuntimeError):
    """A check or wait_until in the scene failed (exit code 1)."""


class LockBusyError(RuntimeError):
    """Required lock lane is held (exit code 3)."""


class DiskSpaceError(RuntimeError):
    """Internal disk free space is below the heavy-lock safety floor (exit code 4)."""


class SceneSession(native.Fixture):
    """Fixture plus the goron97 walker, without the goron97 room-specific checks."""

    axis = goron.Route.axis
    walk = goron.Route.walk
    tap = goron.Route.tap
    until = goron.Route.until
    neutral = goron.Route.neutral
    check = goron.Route.check

    def __init__(self, args, bridge, log_path: Path):
        super().__init__(args, bridge)
        self.deadline = time.monotonic() + SCENE_DEADLINE
        self.route = {"paths": {}}
        self.last, self.phase, self.step_kind = None, "boot", "boot"
        self.frame_count, self.last_advance = None, 0
        self.recorder = None
        self.watch = {}
        self.trace: list[dict] = []
        self.result.update(checks=[], steps=[], walks=[], actions=[])
        self.log = log_path.open("w")
        self.promo = promo.PromoConfig()
        self.pstats = promo.PromoStats()
        self.need_foes = False
        self.foes: list = []
        self.work = log_path.parent
        self.scene_records = False
        self._last_low_wram: bytes | None = None
        self.cpu_profiler: qa_cpu_profiler.CpuProfiler | None = None
        self.oam_monitor: qa_item_actions.OamMonitor | None = None
        self.pixel_inspector: qa_pixel_inspector.VideoPixelInspector | None = None
        self.telemetry_recorder: qa_pixel_inspector.TelemetryRecorder | None = None
        self.telemetry_every: int = 1
        self._telemetry_tick: int = 0

    def _promo_pre_frame(self):
        """Promo staging pokes before each frame (no readback: they run every frame)."""
        cfg = self.promo
        if cfg.invincible:
            self.b.write_memory(promo.INVULN, 1)
        if cfg.refill_hp or cfg.refill_magic:
            save = self.block(promo.HP_MAX, 3)  # $7EF36C max, $7EF36D hp, $7EF36E magic
            if cfg.refill_hp and save[1] < save[0]:
                self.b.write_memory(promo.HP, save[0])
            if cfg.refill_magic and save[2] < 0x80:
                self.b.write_memory(promo.MAGIC, 0x80)

    def read_foes(self, cfg=None):
        self.foes = promo.parse_foes(self.block(promo.SPRITE_BASE, promo.SPRITE_LEN), cfg or self.promo)
        return self.foes

    def _promo_post_frame(self, s):
        cfg, st = self.promo, self.pstats
        if self.scene_records and self.recorder is None:
            return  # framing is judged on the recorded take only
        st.frames += 1
        if not promo.in_safe_area(s["sx"], s["sy"], cfg.safe_area):
            st.offscreen_frames += 1
            if st.first_offscreen is None:
                st.first_offscreen = {"frame": s["frame"], "phase": self.phase,
                                      "sx": promo.signed16(s["sx"]), "sy": promo.signed16(s["sy"])}
        if self.need_foes or cfg.foe_buffer:
            foes = self.read_foes()
            near = promo.nearest(foes, s["x"], s["y"])
            if near is not None:
                d = promo.distance(near, s["x"], s["y"])
                st.min_foe_distance = d if st.min_foe_distance is None else min(st.min_foe_distance, d)
                if cfg.foe_buffer and d < cfg.foe_buffer:
                    st.crowded_frames += 1
        st.hp_low = s["hp"] if st.hp_low is None else min(st.hp_low, s["hp"])

    def still(self, name, *, skip_hurt_flicker: bool = False):
        if skip_hurt_flicker and self.r8(0x7E031F) >= 4:
            self.advance("", 1)
        shot = self.b.screenshot()
        require(shot, f"SCREENSHOT failed for still {name}")
        folder = self.work / "stills"
        folder.mkdir(exist_ok=True)
        still_idx = len(self.pstats.stills)
        path = folder / f"{still_idx:02d}-{name}.png"
        path.write_bytes(shot)
        entry = {"name": name, "path": str(path), "frame": self.frame_count,
                 "phase": self.phase, "sx": promo.signed16(self.last["sx"]),
                 "sy": promo.signed16(self.last["sy"]),
                 "in_safe_area": promo.in_safe_area(self.last["sx"], self.last["sy"],
                                                    self.promo.safe_area)}
        if self.oam_monitor is not None:
            oam_rep = self.oam_monitor.sample_session(self, label=f"still:{name}", force=True)
            if oam_rep is not None:
                entry["oam_visible"] = oam_rep["visible_count"]
                entry["oam_issues"] = len(oam_rep["issues"])
        if self.pixel_inspector is not None:
            anoms = self.pixel_inspector.inspect_session_frame(
                self, frame_index=still_idx, shot_png=shot, label=name,
            )
            self.pixel_inspector.add_milestone(name, shot, f"f{self.frame_count}")
            entry["pixel_anomalies"] = len(anoms)
        self.pstats.stills.append(entry)
        return path

    # ---- High-level item & boss playtest helpers (usable from Python drivers) ----

    def equip_item(self, item, *, button: str = "Y", method: str = "auto", max_steps: int = 28):
        return qa_item_actions.equip_item(self, item, button=button, method=method, max_steps=max_steps)

    def rocs_cape_jump(self, **kwargs):
        kwargs.setdefault("oam_monitor", self.oam_monitor)
        return qa_item_actions.rocs_cape_jump(self, **kwargs)

    def rocs_cape_glide(self, **kwargs):
        kwargs.setdefault("oam_monitor", self.oam_monitor)
        return qa_item_actions.rocs_cape_glide(self, **kwargs)

    def gust_jar_suck(self, **kwargs):
        kwargs.setdefault("oam_monitor", self.oam_monitor)
        return qa_item_actions.gust_jar_suck(self, **kwargs)

    def gust_jar_fire(self, **kwargs):
        kwargs.setdefault("oam_monitor", self.oam_monitor)
        return qa_item_actions.gust_jar_fire(self, **kwargs)

    def face_toward(self, target, **kwargs):
        return qa_item_actions.face_toward(self, target, **kwargs)

    def jump_to_carrier(self, carrier, **kwargs):
        kwargs.setdefault("oam_monitor", self.oam_monitor)
        return qa_item_actions.jump_to_carrier(self, carrier, **kwargs)

    def wait_until_safe(self, predicate, max_frames: int, **kwargs):
        return qa_item_actions.wait_until_safe(self, predicate, max_frames, **kwargs)

    def holeprobe(self, label: str = ""):
        mon = self.oam_monitor or qa_item_actions.OamMonitor()
        return mon.sample_session(self, label=label or self.phase, force=True)

    def r8(self, address):
        return self.block(address, 1)[0]

    def read(self, address, size):
        data = self.block(address, size)
        return int.from_bytes(data, "little")

    def snap(self):
        low = self.block(0x7E0000, 0x100)
        self._last_low_wram = bytes(low)
        save = self.block(0x7EF36D, 1)
        word = lambda o: low[o] | low[o + 1] << 8  # noqa: E731
        room = word(0xA0)
        bx, by = (room & 15) * 512, (room >> 4) * 512
        self.last = {"module": low[0x10], "submodule": low[0x11], "indoors": low[0x1B], "room": room,
                     "x": word(0x22), "y": word(0x20), "lx": word(0x22) - bx, "ly": word(0x20) - by,
                     "z": low[0x24], "pit": low[0x5B], "nmi": low[0x1A],
                     "layer": low[0xEE], "dir": low[0x2F], "mounted": low[0x35], "hp": save[0],
                     "frame": self.frame_count or 0}
        self.last["sx"], self.last["sy"] = promo.screen_pos(low)
        return self.last

    def chunk(self):
        return 1 if self.last and self.last["submodule"] != 0 else 4

    def advance(self, button="", frames=1):
        require(type(frames) is int and 1 <= frames <= 4, "advance takes 1..4 frames per FRAME call")
        if self.recorder is not None:
            frames = 1  # one PNG per emulated frame; callers count self.last_advance
        info = self.check_owner()
        require(self.paused(), "FRAME requires paused owned CPU")
        self._promo_pre_frame()
        self.input(button)
        before = native.number(info["frameCount"])
        try:
            require(self.b.send_command("FRAME", {"count": str(frames)}).get("success"), "FRAME rejected")
            until = min(self.deadline, time.monotonic() + 5)
            while time.monotonic() < until:
                after = native.number(self.b.get_rom_info()["frameCount"])
                if after >= before + frames and self.paused():
                    require(after <= before + frames + 1, "FRAME overshoot")
                    break
                time.sleep(0.005)
            else:
                raise RuntimeError("FRAME timeout")
        finally:
            self.input("")
        self.frame_count, self.last_advance = after, after - before
        if self.recorder is not None:
            self.recorder.capture(self.b, after)
        s = self.snap()
        if self.cpu_profiler is not None:
            self.cpu_profiler.sample_live(
                self.b, emu_frame=self.frame_count, phase=self.phase, low_wram=self._last_low_wram,
            )
        if self.oam_monitor is not None:
            self.oam_monitor.sample_session(self, label=self.phase)
        if self.telemetry_recorder is not None and (self.recorder is not None or not self.scene_records):
            self._telemetry_tick += 1
            if self._telemetry_tick == 1 or (self._telemetry_tick - 1) % max(1, self.telemetry_every) == 0:
                vf = telemetry_video_frame(self.recorder, self.frame_count)
                self.telemetry_recorder.sample_session(self, video_frame=vf, phase=self.phase)
        if self.promo.active or self.need_foes:
            self._promo_post_frame(s)
        row = {"phase": self.phase, "button": button, "frames": frames, **s}
        self.trace.append({
            "phase": self.phase,
            "kind": self.step_kind,
            "button": button,
            "frames": self.last_advance,
            "x": s["x"],
            "y": s["y"],
        })
        if self.watch:
            row["watch"] = {name: self.evaluate(expr) for name, expr in self.watch.items()}
        self.log.write(json.dumps(row) + "\n")
        return s

    def hold(self, button, frames):
        spent = 0
        while spent < frames:
            self.advance(button, min(4, frames - spent))
            spent += self.last_advance

    def names(self):
        names = dict(self.last)
        foes = self.read_foes()
        near = promo.nearest(foes, names["x"], names["y"])
        names.update(
            foes=len(foes),
            near=999 if near is None else promo.distance(near, names["x"], names["y"]),
            cape_state=self.r8(qa_item_actions.ROCS_CAPE_STATE),
            gust_state=self.r8(qa_item_actions.GUST_JAR_STATE),
        )
        return names

    def evaluate(self, expr):
        return expr.evaluate(self.read, self.names())


# ---------------------------------------------------------------- boot ----

def _settings_template():
    for path in SETTINGS_TEMPLATES:
        if path.is_file():
            return path
    raise RuntimeError("no Mesen2 settings.json template found; looked in "
                       + ", ".join(map(str, SETTINGS_TEMPLATES)))


def profile_settings(cfg: dict, profile: Path) -> dict:
    """Private-profile settings: own save folders, fixed save name, deterministic power-on, audio on."""
    prefs = cfg.setdefault("Preferences", {})
    for kind, folder in (("SaveData", "Saves"), ("SaveState", "SaveStates")):
        prefs["Override" + kind + "Folder"] = True
        prefs[kind + "Folder"] = str(profile / folder)
    cfg.setdefault("Oracle", {})["PersistentSaveName"] = "scene"
    cfg.setdefault("Snes", {}).update(POWER_ON)
    cfg.setdefault("Audio", {}).update(AUDIO)
    return cfg


def _owned(pid, rom):
    try:
        command = subprocess.check_output(["/bin/ps", "-p", str(pid), "-o", "command="], text=True)
    except subprocess.CalledProcessError:
        return False
    return "--headless" in command and str(rom) in command


class PrivateMesen:
    """One headless instance this process launched; never anything else."""

    def __init__(self, rom: Path, work: Path, seed_srm: Path | None, owner: str):
        self.name = f"scene-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        require(FORBIDDEN not in self.name and FORBIDDEN not in str(work), "refusing the oos-rc-play session")
        self.owner, self.work = owner, work
        self.socket = f"/tmp/mesen2-{self.name}.sock"
        self.status = Path(f"/tmp/mesen2-{self.name}.status")
        require(not Path(self.socket).exists() and not self.status.exists(),
                f"socket/status for {self.name} already exist; refusing to attach to someone else's instance")
        self.profile = work / "profile"
        self.rom = work / "scene.sfc"
        self.pid = None
        self._launched = False
        shutil.copy2(rom, self.rom)
        for folder in ("Saves", "SaveStates"):
            (self.profile / folder).mkdir(parents=True, exist_ok=True)
        cfg = json.loads(_settings_template().read_text(encoding="utf-8-sig"))
        (self.profile / "settings.json").write_text(json.dumps(profile_settings(cfg, self.profile)))
        if seed_srm is not None:
            require(seed_srm.stat().st_size == 8192, f"{seed_srm}: expected an 8192-byte SRM")
            shutil.copy2(seed_srm, self.profile / "Saves" / "scene.srm")

    def launch(self):
        self._launched = True
        cmd = ["/usr/sbin/taskpolicy", "-b", "nice", "-n", "10", "bash", str(LAUNCHER), "--headless",
               "--no-save-settings", "--no-copy-settings", "--no-register", "--no-seed-project-states",
               "--no-state-set", "--instance", self.name, "--owner", self.owner, "--home", str(self.profile),
               "--socket", self.socket, "--rom", str(self.rom), "--app", str(APP)]
        with (self.work / "launch.log").open("w") as out:
            subprocess.run(cmd, cwd=REPO, stdout=out, stderr=subprocess.STDOUT, check=True, timeout=30)
        for _ in range(200):
            if self.status.exists():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError(f"Mesen status file {self.status} never appeared (see {self.work}/launch.log)")
        self.pid = int(json.loads(self.status.read_text())["pid"])
        require(_owned(self.pid, self.rom), f"pid {self.pid} is not our headless private ROM process")

    def stop(self):
        if self.pid is None and self._launched and self.status.exists():
            try:
                self.pid = int(json.loads(self.status.read_text()).get("pid"))
            except (OSError, ValueError, TypeError):
                self.pid = None
        if self.pid and _owned(self.pid, self.rom):
            for sig, tries in ((signal.SIGTERM, 50), (signal.SIGKILL, 20)):
                try:
                    os.kill(self.pid, sig)
                except ProcessLookupError:
                    break
                for _ in range(tries):
                    if not _owned(self.pid, self.rom):
                        break
                    time.sleep(0.1)
                if not _owned(self.pid, self.rom):
                    break
        if self._launched and (self.pid is None or not _owned(self.pid, self.rom)):
            Path(self.socket).unlink(missing_ok=True)
            self.status.unlink(missing_ok=True)


def _connect(m: PrivateMesen):
    from mesen2_client_lib.bridge import MesenBridge
    bridge = MesenBridge(m.socket, auto_reconnect=False, max_retries=0)
    sha1 = hashlib.sha1(m.rom.read_bytes()).hexdigest()
    for _ in range(100):
        if str(bridge.get_rom_info().get("sha1", "")).lower() == sha1:
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("ROM identity did not settle")
    _pause_settled(bridge)
    for _ in range(50):
        if bridge.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"}).get("success"):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("controller INPUT not ready")
    return bridge, sha1


def _wait(s: SceneSession, predicate, frames, what):
    spent = 0
    while spent < frames:
        if predicate(s.last):
            return
        s.advance("", 4)
        spent += s.last_advance
    raise RuntimeError(f"boot: {what} not reached after {frames} frames; last {s.last}")


def _align_boot(s: SceneSession, target: int = BOOT_ALIGN_FRAME):
    """Advance input-free, one frame at a time, until the absolute emulated frame is `target`."""
    now = native.number(s.b.get_rom_info()["frameCount"])
    if now > target:
        raise RuntimeError(f"boot: first pause at emulated frame {now}, past the align frame {target}")
    s.frame_count = now
    while s.frame_count < target:
        s.advance("", 1)
    s.snap()
    require(s.frame_count == target, f"boot align ended on frame {s.frame_count}, wanted {target}")


def _cold_boot(s: SceneSession, *, after_reset: bool = False):
    """Title -> file select -> file 1, by controller only (boot_native.py pattern)."""
    if after_reset:
        now = native.number(s.b.get_rom_info()["frameCount"])
        s.frame_count = now
        if now < BOOT_ALIGN_FRAME:
            _align_boot(s)
        else:
            s.hold("", 60)
    else:
        _align_boot(s)
    _wait(s, lambda v: v["module"] == 0 and v["submodule"] == 8, 2700, "title (module 0/8)")
    s.tap("Start", 120)
    _wait(s, lambda v: v["module"] == 1 and v["submodule"] == 5, 300, "file select (module 1/5)")
    s.tap("Start", 180)
    _wait(s, lambda v: v["module"] in (7, 9) and v["submodule"] == 0, 1800, "gameplay (module 7/9, sub 0)")


def _apply_fixtures(s: SceneSession, paths):
    for path in paths:
        _poke(s, load_fixture(path), str(path))


def _poke(s: SceneSession, writes, source):
    require(s.paused(), "RAM writes need a paused CPU")
    for addr, kind, value in writes:
        size = 1 if kind == "u8" else 2
        before = s.read(addr, size)
        for i in range(size):
            require(s.b.write_memory(addr + i, (value >> (8 * i)) & 0xFF), f"write {addr:06X} rejected")
        after = s.read(addr, size)
        s.result["writes"].append({"source": source, "addr": f"{addr:06X}", "before": before,
                                   "value": value, "readback": after})
        require(after == value, f"{source}: readback {addr:06X}={after:#x}, wanted {value:#x}")


def _load_entrance(s: SceneSession, entrance: int):
    """oracle_cheats warp_entrance(method="reload") pokes, then wait for room play.

    Same-world only: the pokes keep $7EF3CA/$0FFF (the scene's save decides the world).
    Follower $02 makes Underworld_LoadEntrance load the spawn point instead.
    """
    if s.r8(FOLLOWER) == 0x02:
        raise SceneFailed(f"entrance {entrance:#04x}: follower $02 loads the spawn point; clear $7EF3CC")
    _poke(s, [(ENTRANCE, "u16", entrance), (CONTINUE_FLAG, "u8", 1), (RESPAWN_FLAG, "u8", 0),
              (0x7E001B, "u8", 1), (0x7E0011, "u8", 0), (0x7E00B0, "u8", 0), (0x7E0010, "u8", 0x05)],
          f"entrance {entrance:#04x}")
    s.neutral(4)
    _wait(s, lambda v: v["module"] in (7, 9) and v["submodule"] == 0, 900,
          f"entrance {entrance:#04x} room play (module 7/9, sub 0)")


def _menu_tap(s: SceneSession, button):
    s.advance(button, 2)
    s.neutral(6)


def _equip(s: SceneSession, step):
    """Equip an item onto Y (default) or X via controller menu or poke."""
    item = step.args["item"]
    button = step.args.get("button", "Y")
    method = step.args.get("method", "menu")
    try:
        res = qa_item_actions.equip_item(s, item, button=button, method=method)
    except qa_item_actions.ActionFailed as err:
        raise SceneFailed(f"{step.label()}: {err}") from None
    s.result.setdefault("actions", []).append({"step": step.index, "kind": "equip", **res})


# Native recording route: Codex's accepted capture (promo_campaign_2026-11-02/
# codex-full-frame-assist-20261102/init-gated-full-frame/sunset_init_gated.py:151-190):
# `mesen_studio.py record start <avi> --wav` with no preset/size, so camera=false and the
# whole 256x224 framebuffer goes to the AVI, plus a separate 48 kHz stereo WAV.
STUDIO = Path(os.environ.get("OOS_MESEN_STUDIO") or Path.home() / (
    ".context/projects/oracle-of-secrets/scratchpad/handoffs/promo_capture_2026-10-26/"
    "capture-host-recovery/source/tools/studio/mesen_studio.py"))
NATIVE_SIZE = (256, 224)
AV_TOLERANCE = 0.1   # seconds, WAV vs video duration
MIN_MEAN_DB = -60.0  # volumedetect mean_volume floor (silence is about -91 dB)
# Audio on, no background/fast-forward ducking (same values as Codex's producer profile).
AUDIO = {"EnableAudio": True, "MasterVolume": 100, "MuteSoundInBackground": False,
         "ReduceSoundInBackground": False, "ReduceSoundInFastForward": False}


def _tool(name):
    return shutil.which(name) or f"/opt/homebrew/bin/{name}"


def png_size(blob):
    require(len(blob) >= 24 and blob[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "not a PNG")
    return int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big")


def check_record_status(status, avi: Path):
    """Raise unless the recorder took the native full-frame route with its WAV."""
    video, audio = (status or {}).get("video") or {}, (status or {}).get("audio") or {}
    require(video.get("active") is True, f"recorder video not active: {status}")
    require(video.get("camera") is False, f"recorder video went through the camera: {status}")
    require(video.get("path") == str(avi), f"recorder video path {video.get('path')!r}, wanted {str(avi)!r}")
    require(audio.get("active") is True, f"recorder WAV not active: {status}")
    require(audio.get("path") == str(avi.with_suffix(".wav")),
            f"recorder WAV path {audio.get('path')!r}, wanted {str(avi.with_suffix('.wav'))!r}")


def check_record_stopped(status):
    video, audio = (status or {}).get("video") or {}, (status or {}).get("audio") or {}
    require(video.get("active") is not True and audio.get("active") is not True,
            f"recorder still active after stop: {status}")


def mean_volume(log):
    """mean_volume in dB from an ffmpeg volumedetect log."""
    for line in log.splitlines():
        if "mean_volume:" in line:
            return float(line.split("mean_volume:")[1].split()[0])
    raise RuntimeError("volumedetect printed no mean_volume")


class Recorder:
    """Native Mesen AVI (ZMBV, 256x224) + WAV between record start/stop, muxed to mp4.

    The mp4 keeps every AVI frame (no trim, crop or frame-rate change), scaled
    `scale`x nearest-neighbour (default 3x -> 768x672; 4x -> 1024x896), with
    the WAV as AAC audio. The AVI and WAV stay.
    """

    def __init__(self, work: Path, mp4: Path, *, scale: int = 3):
        self.work, self.mp4, self.scale = work, mp4, max(1, int(scale))
        self.avi, self.wav = mp4.with_suffix(".avi"), mp4.with_suffix(".wav")
        self.count, self.first, self.active, self.report = 0, None, False, {}
        for path in (self.mp4, self.avi, self.wav):
            require(not path.exists(), f"{path} exists; record never overwrites")

    def studio(self, socket, *args):
        result = subprocess.run([sys.executable, str(STUDIO), "--socket", socket, *args], capture_output=True,
                                text=True, timeout=15, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        with (self.work / "studio.log").open("a") as log:
            log.write(f"$ studio {' '.join(args)}\nrc={result.returncode}\n{result.stdout}{result.stderr}\n")
        if result.returncode != 0:
            raise RuntimeError(f"studio {' '.join(args)} failed rc={result.returncode}: "
                               f"{(result.stderr or result.stdout).strip()}")
        return result.stdout

    def start(self, s):
        require(STUDIO.is_file(), f"mesen_studio.py not found: {STUDIO} (set OOS_MESEN_STUDIO)")
        s.check_owner()
        require(s.paused(), "record start needs a paused CPU")
        before = native.number(s.b.get_rom_info()["frameCount"])
        shot = s.b.screenshot()
        require(shot, "pre-record SCREENSHOT failed")
        (self.work / "record-viewport.png").write_bytes(shot)
        require(png_size(shot) == NATIVE_SIZE, f"pre-record viewport is {png_size(shot)}, wanted {NATIVE_SIZE}")
        self.studio(s.a.socket, "record", "start", str(self.avi), "--wav")
        status = json.loads(self.studio(s.a.socket, "record", "status"))
        (self.work / "record-status-start.json").write_text(json.dumps(status, indent=2) + "\n")
        self.report.update(status_start=status, start_frame=before)
        check_record_status(status, self.avi)
        s.check_owner()
        require(s.paused() and native.number(s.b.get_rom_info()["frameCount"]) == before,
                "record start advanced emulated frames")
        self.active = True

    def capture(self, bridge, frame):
        self.first = frame if self.first is None else self.first
        self.count += 1

    def stop(self, s):
        if not self.active:
            return
        self.active = False
        self.studio(s.a.socket, "record", "stop")
        status = json.loads(self.studio(s.a.socket, "record", "status"))
        (self.work / "record-status-stop.json").write_text(json.dumps(status, indent=2) + "\n")
        self.report["status_stop"] = status
        check_record_stopped(status)

    def finish(self):
        """Media checks on the AVI/WAV, then the mp4 mux and its checks. Call after stop()."""
        require(self.count > 0, "record captured no frames")
        ffprobe, ffmpeg = _tool("ffprobe"), _tool("ffmpeg")

        def probe(path):
            out = subprocess.run([ffprobe, "-v", "error", "-count_frames", "-show_entries",
                                  "stream=codec_type,codec_name,width,height,sample_rate,channels,"
                                  "nb_read_frames,avg_frame_rate,start_time,duration",
                                  "-show_entries", "format=duration", "-of", "json", str(path)],
                                 capture_output=True, text=True, timeout=120, check=True)
            return json.loads(out.stdout)

        def stream(data, kind):
            return next((x for x in data["streams"] if x["codec_type"] == kind), None)

        def volume(path):
            out = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-i", str(path), "-map", "0:a:0",
                                  "-af", "volumedetect", "-f", "null", "-"],
                                 capture_output=True, text=True, timeout=120)
            require(out.returncode == 0, f"volumedetect failed on {path}")
            return out.stderr

        avi_probe, wav_probe = probe(self.avi), probe(self.wav)
        video, wav_audio = stream(avi_probe, "video"), stream(wav_probe, "audio")
        require(video is not None, "AVI has no video stream")
        require((int(video["width"]), int(video["height"])) == NATIVE_SIZE,
                f"AVI is {video['width']}x{video['height']}, wanted {NATIVE_SIZE}")
        frames = int(video["nb_read_frames"])
        require(abs(frames - self.count) <= 2, f"AVI has {frames} frames, scene advanced {self.count}")
        require(stream(avi_probe, "audio") is not None, "AVI has no audio stream")
        require(wav_audio is not None and int(wav_audio["sample_rate"]) == 48000 and int(wav_audio["channels"]) == 2,
                f"WAV is not 48 kHz stereo: {wav_audio}")
        fps = Fraction(video["avg_frame_rate"])
        video_s, wav_s = frames / float(fps), float(wav_audio["duration"])
        require(abs(wav_s - video_s) < AV_TOLERANCE, f"WAV {wav_s:.3f}s vs video {video_s:.3f}s")
        wav_log = volume(self.wav)
        (self.work / "volumedetect-wav.log").write_text(wav_log)
        framemd5 = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", str(self.avi), "-map", "0:v:0",
                                   "-f", "framemd5", "-"], capture_output=True, text=True, timeout=300, check=True)
        (self.work / "avi-video.framemd5").write_text(framemd5.stdout)
        frame_hashes = "\n".join(line.rsplit(",", 1)[-1].strip() for line in framemd5.stdout.splitlines()
                                 if line and not line.startswith("#"))
        stills = {}
        for label, index in (("first", 0), ("last", frames - 1)):
            path = self.work / f"{label}-recorded-frame.png"
            subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", str(self.avi), "-map", "0:v:0",
                            "-vf", f"select=eq(n\\,{index})", "-fps_mode", "passthrough", "-frames:v", "1",
                            str(path)], capture_output=True, timeout=60, check=True)
            require(png_size(path.read_bytes()) == NATIVE_SIZE, f"{path} is not 256x224")
            stills[label] = {"index": index, "path": str(path), "sha256": _sha(path)}

        cmd = [ffmpeg, "-hide_banner", "-loglevel", "warning", "-nostdin", "-i", str(self.avi), "-i", str(self.wav),
               "-map", "0:v:0", "-map", "1:a:0", "-vf", f"scale=iw*{self.scale}:ih*{self.scale}:flags=neighbor,format=yuv420p",
               "-c:v", "libx264", "-preset", "slow", "-crf", "14", "-c:a", "aac", "-b:a", "192k",
               "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(self.mp4)]
        subprocess.run(cmd, check=True, timeout=900)
        mp4_probe = probe(self.mp4)
        mv, ma = stream(mp4_probe, "video"), stream(mp4_probe, "audio")
        require(ma is not None and ma["codec_name"] == "aac", "mp4 has no AAC audio stream")
        require(mv is not None and int(mv["nb_read_frames"]) == frames, "mp4 frame count differs from the AVI")
        mp4_video_s, mp4_audio_s = float(mv["duration"]), float(ma["duration"])
        require(abs(mp4_audio_s - mp4_video_s) < AV_TOLERANCE,
                f"mp4 audio {mp4_audio_s:.3f}s vs video {mp4_video_s:.3f}s")
        mp4_log = volume(self.mp4)
        (self.work / "volumedetect.log").write_text(mp4_log)
        mean = mean_volume(mp4_log)
        require(mean > MIN_MEAN_DB, f"mp4 mean volume {mean} dB is at or below {MIN_MEAN_DB} dB (silence)")
        self.report.update(
            mp4=str(self.mp4), avi=str(self.avi), wav=str(self.wav), audio=True, route="native-avi-wav",
            mp4_sha256=_sha(self.mp4), avi_sha256=_sha(self.avi), wav_sha256=_sha(self.wav),
            captured_frames=self.count, first_frame=self.first, avi_frames=frames, avi_fps=str(fps),
            video_seconds=video_s, wav_seconds=wav_s, wav_minus_video_seconds=wav_s - video_s,
            mp4_video_seconds=mp4_video_s, mp4_audio_seconds=mp4_audio_s,
            mp4_av_difference_seconds=mp4_audio_s - mp4_video_s, mean_volume_db=mean,
            wav_mean_volume_db=mean_volume(wav_log), mp4_size=f"{mv['width']}x{mv['height']}",
            video_frames_sha256=hashlib.sha256(frame_hashes.encode()).hexdigest(), stills=stills,
            scale=self.scale, export_command=cmd)
        return self.report


class FrameRecorder(qa_pixel_inspector.StreamingVideoRecorder):
    """Fallback PNG-stream -> crisp 3x 768x672 @ 60fps MP4 recorder (no mesen_studio.py needed)."""

    def __init__(self, work: Path, mp4: Path, *, scale: int = 3, fps: int = 60, save_pngs: bool = False):
        require(not mp4.exists(), f"{mp4} exists; record never overwrites")
        self.work = work
        self.mp4 = mp4
        self.avi = None
        super().__init__(
            mp4,
            fps=fps,
            scale=scale,
            save_png_dir=(work / "frames") if save_pngs else None,
            overwrite=False,
        )

    def start(self, s):
        s.check_owner()
        require(s.paused(), "record start needs a paused CPU")
        super().start(s)


def telemetry_video_frame(recorder, frame_count: int | None) -> int | None:
    """Compute exact 0-based video frame index for paired telemetry snapshots.

    Native Mesen AVI (`Recorder`) records every emulated frame after `start_frame`,
    so derive the index from `frame_count - start_frame - 1` rather than the
    number of `advance()` calls. `FrameRecorder` writes one PNG per `capture()`,
    so `recorder.count - 1` matches the encoded stream directly.
    """
    if recorder is None:
        return None
    if getattr(recorder, "avi", None) is not None:
        start = (getattr(recorder, "report", None) or {}).get("start_frame")
        if start is not None and frame_count is not None:
            return max(0, int(frame_count) - int(start) - 1)
    count = getattr(recorder, "count", 0)
    return max(0, int(count) - 1) if count > 0 else 0


def make_recorder(work: Path, mp4: Path, *, scale: int = 3, mode: str = "auto"):
    """Select native Mesen AVI+WAV Recorder or PNG-stream FrameRecorder."""
    mode = str(mode).strip().lower()
    if mode == "frames" or (mode == "auto" and not STUDIO.is_file()):
        return FrameRecorder(work, mp4, scale=scale)
    return Recorder(work, mp4, scale=scale)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------------------------------------------------------------- steps ----

def _walk_to(s: SceneSession, step):
    a = step.args
    v = s.last
    if v["module"] != 7 or not v["indoors"]:
        raise SceneFailed(f"{step.label()}: walk_to needs underworld gameplay (module 7, indoors); "
                          f"got module {v['module']:02X} indoors {v['indoors']}")
    base = pathfind.colmap_address(v["layer"])
    grid = pathfind.Grid(s.block(base, pathfind.LAYER_SIZE), allow_doors=a["allow_doors"],
                         allow_hazard_edge=a["allow_hazard_edge"], blocked=set(a["blocked"]),
                         clearance_px=a["clearance_px"])
    try:
        points = pathfind.find_path(grid, (v["lx"], v["ly"]), (a["x"], a["y"]))
    except pathfind.NoPathError as error:
        raise SceneFailed(f"{step.label()}: room {v['room']:03X} layer {v['layer']}: {error}") from None
    name = f"step{step.index}"
    s.route["paths"][name] = points
    s.walk(name)
    s.result["walks"].append({"step": step.index, "room": f"{v['room']:03X}", "layer": v["layer"],
                              "colmap": f"{base:06X}", "from": [v["lx"], v["ly"]], "to": [a["x"], a["y"]],
                              "waypoints": points, "arrived": [s.last["lx"], s.last["ly"]],
                              "clearance_px": grid.clearance_px})
    ok = abs(s.last["lx"] - a["x"]) <= 2 and abs(s.last["ly"] - a["y"]) <= 2
    if not ok:
        raise SceneFailed(f"{step.label()}: stopped at ({s.last['lx']}, {s.last['ly']}), "
                          f"target ({a['x']}, {a['y']}); nearest free node was used")


def _walk_path(s: SceneSession, step):
    for i, point in enumerate(step.args["points"]):
        sub = SimpleNamespace(args=point["walk"], index=step.index,
                              label=lambda i=i: f"{step.label()} point {i}")
        _walk_to(s, sub)
        if point["face"]:
            s.advance(DIRECTION_BUTTON[point["face"]], 1)
            s.neutral(2)
        if point["hold"]:
            s.hold("", point["hold"])
        if point["snap"]:
            s.still(point["snap"])


DIRECTION_BUTTON = {"up": "Up", "down": "Down", "left": "Left", "right": "Right"}
OW_STALL_FRAMES = 12   # frames without movement (submodule 0) before a re-plan
OW_PUSH_FRAMES = 120   # edge push budget before the scroll must start
OW_SCROLL_FRAMES = 900  # scroll + area load budget back to module 9, submodule 0


def _ow_ready(v) -> bool:
    return v["module"] == 9 and v["submodule"] == 0 and not v["indoors"]


def _ow_tiles(s: SceneSession) -> ow_pathfind.OverworldTiles:
    if s.ow_tables is None:
        s.ow_tables = ow_pathfind.TileTables.for_rom(s.rom_path)
    return ow_pathfind.OverworldTiles.from_reader(s.rom_bytes, s.ow_tables, lambda addr: s.read(addr, 2),
                                                  s.block, probes=ow_pathfind.BODY_PROBES)


def _ow_seek(s: SceneSession, target, frame_cap: int) -> str:
    """Short D-pad holds toward world point `target`.

    Returns arrived | stalled | transition (submodule left 0) | module (left module 9) | timeout.
    """
    still = 0
    while True:
        v = s.last
        if v["module"] != 9:
            return "module"
        if v["submodule"] != 0:
            return "transition"
        buttons, frames = ow_pathfind.dpad_toward((v["x"], v["y"]), target)
        if not buttons:
            return "arrived"
        if (s.frame_count or 0) >= frame_cap:
            return "timeout"
        here = (v["x"], v["y"])
        s.advance(buttons, frames)
        moved = (s.last["x"], s.last["y"]) != here
        still = 0 if moved or s.last["submodule"] != 0 else still + s.last_advance
        if still >= OW_STALL_FRAMES:
            return "stalled"


def _ow_cross(s: SceneSession, side: str, frame: ow_pathfind.AreaFrame, frame_cap: int) -> str:
    """Hold toward `side` until the scroll starts, then until play resumes in a new area.

    Returns crossed | stalled | module | timeout.
    """
    button = DIRECTION_BUTTON[side]
    spent, still = 0, 0
    while _ow_ready(s.last):
        if spent >= OW_PUSH_FRAMES or (s.frame_count or 0) >= frame_cap:
            return "stalled" if spent >= OW_PUSH_FRAMES else "timeout"
        here = (s.last["x"], s.last["y"])
        s.advance(button, 4)
        spent += s.last_advance
        still = 0 if (s.last["x"], s.last["y"]) != here else still + s.last_advance
        if still >= OW_STALL_FRAMES and _ow_ready(s.last):
            return "stalled"
    spent = 0
    while not _ow_ready(s.last):
        if s.last["indoors"]:
            return "module"
        if spent >= OW_SCROLL_FRAMES:
            return "timeout"
        s.advance(button, 1)
        spent += s.last_advance
    after = ow_pathfind.OverworldTiles.read_frame(lambda addr: s.read(addr, 2))
    return "crossed" if after.origin != frame.origin else "stalled"


def _ow_walk_to(s: SceneSession, step):
    """Route Link across overworld areas to area-local (x, y); see scenefile ow_walk_to."""
    a = step.args
    v = s.last
    if not _ow_ready(v):
        raise SceneFailed(f"{step.label()}: ow_walk_to needs overworld play (module 9, submodule 0, "
                          f"outdoors); got module {v['module']:02X} sub {v['submodule']:02X} "
                          f"indoors {v['indoors']}")
    frame = ow_pathfind.OverworldTiles.read_frame(lambda addr: s.read(addr, 2))
    ox, oy = ow_pathfind.area_origin(a["area"]) if a["area"] is not None else frame.origin
    goal = (ox + a["x"], oy + a["y"])
    start_frame = s.frame_count or 0
    frame_cap = start_frame + a["max_frames"]
    report = {"step": step.index, "kind": "ow_walk_to", "from": [v["x"], v["y"]],
              "start_area": f"{s.r8(0x7E008A):02X}", "goal": list(goal),
              "goal_local": [a["x"], a["y"]], "legs": [], "crossings": [], "stalls": []}
    s.result["walks"].append(report)
    blocked: list = []
    replans = 0

    def fail(why):
        report.update(arrived=[s.last["x"], s.last["y"]], frames=(s.frame_count or 0) - start_frame)
        raise SceneFailed(f"{step.label()}: {why} (at {s.last['x']},{s.last['y']}, goal {goal})")

    def replan(why, box=None):
        nonlocal replans
        replans += 1
        report["stalls"].append({"at": [s.last["x"], s.last["y"]], "why": why, "box": box})
        if replans > a["max_replans"]:
            fail(f"{replans - 1} re-plans used up; last: {why}")
        if box is not None:
            blocked.append(box)

    while True:
        try:
            tiles = _ow_tiles(s)
        except ow_pathfind.NoRouteError as error:
            fail(str(error))
        frame = tiles.frame
        bounds = frame.link_bounds()
        here = (s.last["x"], s.last["y"])
        side = frame.exit_side(*goal)
        if side is None:
            path = tiles.route(here, goal, bounds, nearest=True, blocked=tuple(blocked), log=None)
            if path and path[-1] != goal and tiles.fits(*goal, blocked) \
                    and tiles.clear_line(path[-1], goal, blocked):
                path.append(goal)
        else:
            path = tiles.route_to_edge(here, side, goal, bounds, blocked=tuple(blocked))
        if not path:
            if blocked:
                blocked.clear()
                replan(f"no route with {len(report['stalls'])} stall boxes; cleared them")
                continue
            dump = s.work / f"ow_step{step.index}_map16.bin"
            dump.write_bytes(tiles.buf)
            dump.with_suffix(".json").write_text(json.dumps(
                {"frame": [frame.v0708, frame.v070A, frame.v070C, frame.v070E], "link": list(here),
                 "goal": list(goal), "side": side, "blocked": blocked}))
            fail(f"no route {'to the ' + side + ' edge' if side else 'to the goal'} "
                 f"in area origin {frame.origin} size {frame.size}; map16 buffer saved to {dump}")
        if a["smooth"]:
            path = tiles.smooth(path, blocked)
        report["legs"].append({"origin": list(frame.origin), "size": list(frame.size), "exit": side,
                               "waypoints": [list(p) for p in path]})
        status, waypoint = "arrived", here
        for waypoint in path[1:] if len(path) > 1 else path:
            status = _ow_seek(s, waypoint, frame_cap)
            if status != "arrived":
                break
        if status == "stalled":
            replan(f"stalled toward {waypoint}",
                   ow_pathfind.blocking_box((s.last["x"], s.last["y"]), waypoint))
            continue
        if status == "transition" and side is not None:
            status = "arrived"  # the scroll started before the last edge node; _ow_cross waits it out
        if status == "transition":
            # An edge we did not aim for (or a scripted scroll): finish it, then re-plan.
            settled = 0
            while not _ow_ready(s.last) and settled < OW_SCROLL_FRAMES and s.last["module"] == 9:
                s.advance("", 1)
                settled += s.last_advance
            if not _ow_ready(s.last):
                fail(f"unplanned transition did not settle (module {s.last['module']:02X} "
                     f"sub {s.last['submodule']:02X})")
            blocked.clear()
            replan("unplanned area transition")
            continue
        if status == "module":
            fail(f"left overworld play (module {s.last['module']:02X}); a door or warp tile?")
        if status == "timeout":
            fail(f"max_frames {a['max_frames']} spent")
        if side is not None:
            before = frame.origin
            crossed = _ow_cross(s, side, frame, frame_cap)
            if crossed == "crossed":
                after = ow_pathfind.OverworldTiles.read_frame(lambda addr: s.read(addr, 2))
                report["crossings"].append({"side": side, "from_origin": list(before),
                                            "to_origin": list(after.origin),
                                            "area": f"{s.r8(0x7E008A):02X}",
                                            "at": [s.last["x"], s.last["y"]], "frame": s.frame_count})
                blocked.clear()
                continue
            if crossed in ("module", "timeout"):
                fail(f"edge crossing {side}: {crossed}")
            replan(f"edge push {side} did not scroll",
                   ow_pathfind.edge_box(bounds, side, (s.last["x"], s.last["y"])))
            continue
        arrived = (s.last["x"], s.last["y"])
        miss = max(abs(arrived[0] - goal[0]), abs(arrived[1] - goal[1]))
        report.update(arrived=list(arrived), area=f"{s.r8(0x7E008A):02X}", replans=replans,
                      frames=(s.frame_count or 0) - start_frame, miss_px=miss)
        if miss > a["tolerance"] and not a["nearest"]:
            fail(f"goal unreachable; nearest reachable point is {miss} px off "
                 f"(set nearest: true to accept it)")
        return


def _fight(s: SceneSession, step):
    """Enemy-aware take: promo.decide() each tick, 4-frame moves, swings in range."""
    a = step.args
    plan = promo.FightPlan(standoff=a["standoff"], reach=a["reach"], align=a["align"], retreat=a["retreat"])
    cfg = replace(s.promo, only=a["only"] or s.promo.only)
    start = s.frame_count or 0
    attacks, stuck, ticks = 0, 0, {"idle": 0, "move": 0, "attack": 0, "retreat": 0, "sidestep": 0}
    hits, last_hp = 0, {}
    s.need_foes = True
    try:
        while (s.frame_count or 0) - start < a["frames"]:
            if a["until"] is not None and s.evaluate(a["until"]):
                break
            foes = s.read_foes(cfg)
            for foe in foes:
                if foe.slot in last_hp and foe.hp < last_hp[foe.slot]:
                    hits += 1
                last_hp[foe.slot] = foe.hp
            if not foes and a["until"] is None:
                break
            x, y = s.last["x"], s.last["y"]
            target = promo.nearest(foes, x, y)
            action, buttons = promo.decide(target, x, y, plan, stuck)
            ticks[action] += 1
            if action == "attack":
                s.advance(buttons[0], 1)
                if a["charge"]:
                    s.hold(a["attack"], a["charge"])
                else:
                    s.hold(a["attack"], a["swing_frames"])
                s.neutral(max(1, a["recover"]))
                attacks += 1
                stuck = 0
            elif action == "idle":
                s.neutral(4)
            else:
                s.hold(",".join(buttons), 12 if action == "sidestep" else 4)
                moved = (s.last["x"], s.last["y"]) != (x, y)
                stuck = 0 if (moved or action == "sidestep") else stuck + 1
    finally:
        s.need_foes = bool(s.promo.foe_buffer)
    report = {"step": step.index, "attacks": attacks, "foe_hp_drops": hits, "ticks": ticks,
              "frames": (s.frame_count or 0) - start, "foes_left": len(s.foes)}
    s.result.setdefault("fights", []).append(report)
    if attacks < a["min_attacks"]:
        raise SceneFailed(f"{step.label()}: {attacks} attacks, wanted at least {a['min_attacks']} ({report})")


def _run_step(s: SceneSession, step):
    a = step.args
    if step.kind == "walk_to":
        _walk_to(s, step)
    elif step.kind == "ow_walk_to":
        _ow_walk_to(s, step)
    elif step.kind == "walk_path":
        _walk_path(s, step)
    elif step.kind == "fight":
        _fight(s, step)
    elif step.kind == "snap":
        s.still(a["name"])
    elif step.kind == "face":
        # One frame turns Link ($2F) and moves him at most ~2 px; two frames moved 4 px live.
        s.advance(a["button"], 1)
        s.neutral(2)
        if s.last["dir"] != FACING[a["dir"]]:
            raise SceneFailed(f"{step.label()}: $2F DIR={s.last['dir']}, wanted {FACING[a['dir']]}")
    elif step.kind == "equip":
        _equip(s, step)
    elif step.kind == "poke":
        _poke(s, a["writes"], step.label())
    elif step.kind == "press":
        s.hold(a["button"], a["frames"])
        s.neutral(2)
    elif step.kind == "hold":
        s.hold(a["button"], a["frames"])
    elif step.kind == "wait_until":
        if any(k in a for k in ("abort_on_death", "abort_on_pit", "abort_on_softlock_frames")):
            try:
                res = qa_item_actions.wait_until_safe(
                    s,
                    lambda sess: sess.evaluate(a["expr"]),
                    a["max_frames"],
                    abort_on_death=a.get("abort_on_death", True),
                    abort_on_pit=a.get("abort_on_pit", False),
                    abort_on_softlock_frames=a.get("abort_on_softlock_frames", 0),
                    label=a["label"],
                )
            except qa_item_actions.SafetyAbort as err:
                raise SceneFailed(f"{step.label()}: {err}") from None
            if not res["matched"]:
                raise SceneFailed(f"{step.label()}: {a['label']!r} still false after {a['max_frames']} frames")
        else:
            spent = 0
            while not s.evaluate(a["expr"]):
                if spent >= a["max_frames"]:
                    raise SceneFailed(f"{step.label()}: {a['label']!r} still false after {a['max_frames']} frames")
                s.advance("", 1)
                spent += s.last_advance
    elif step.kind == "rocs_cape_jump":
        try:
            res = s.rocs_cape_jump(
                button=a["button"], direction=a["dir"], hold_frames=a["hold_frames"],
                wait_landing=a["wait_landing"], max_air_frames=a["max_air_frames"],
                pit_safe=a["pit_safe"], require_safe_landing=a["require_safe_landing"],
                carrier=a["carrier"], auto_equip=a["auto_equip"], equip_method=a["equip_method"],
            )
        except qa_item_actions.ActionFailed as err:
            raise SceneFailed(f"{step.label()}: {err}") from None
        s.result.setdefault("actions", []).append({"step": step.index, **res})
    elif step.kind == "rocs_cape_glide":
        try:
            res = s.rocs_cape_glide(
                button=a["button"], direction=a["dir"], glide_frames=a["glide_frames"],
                steer=a["steer"], wait_landing=a["wait_landing"], max_frames=a["max_frames"],
                pit_safe=a["pit_safe"], require_safe_landing=a["require_safe_landing"],
                require_glide=a["require_glide"], carrier=a["carrier"],
                auto_equip=a["auto_equip"], equip_method=a["equip_method"],
            )
        except qa_item_actions.ActionFailed as err:
            raise SceneFailed(f"{step.label()}: {err}") from None
        s.result.setdefault("actions", []).append({"step": step.index, **res})
    elif step.kind == "gust_jar_suck":
        try:
            res = s.gust_jar_suck(
                button=a["button"], direction=a["dir"], target=a["target"],
                max_frames=a["max_frames"], min_frames=a["min_frames"],
                target_tier=a["target_tier"], stop_on_capture=a["stop_on_capture"],
                puff_watch_addr=a["puff_watch_addr"], release_after=a["release_after"],
                auto_equip=a["auto_equip"], equip_method=a["equip_method"],
                face_method=a["face_method"],
            )
        except qa_item_actions.ActionFailed as err:
            raise SceneFailed(f"{step.label()}: {err}") from None
        s.result.setdefault("actions", []).append({"step": step.index, **res})
    elif step.kind == "gust_jar_fire":
        try:
            res = s.gust_jar_fire(
                button=a["button"], direction=a["dir"], target=a["target"],
                tap_frames=a["tap_frames"], wait_wave_end=a["wait_wave_end"],
                max_frames=a["max_frames"], face_method=a["face_method"],
            )
        except qa_item_actions.ActionFailed as err:
            raise SceneFailed(f"{step.label()}: {err}") from None
        s.result.setdefault("actions", []).append({"step": step.index, **res})
    elif step.kind == "face_target":
        try:
            res = s.face_toward(a["target"], method=a["method"], verify=a["verify"])
        except qa_item_actions.ActionFailed as err:
            raise SceneFailed(f"{step.label()}: {err}") from None
        s.result.setdefault("actions", []).append({"step": step.index, "kind": "face_target", **res})
    elif step.kind == "check":
        if not s.evaluate(a["expr"]):
            s.result["checks"].append({"phase": s.phase, "name": a["label"], "passed": False})
            raise SceneFailed(f"{step.label()}: check failed: {a['label']!r} (state {s.last})")
        s.result["checks"].append({"phase": s.phase, "name": a["label"], "passed": True})
    elif step.kind == "record":
        if a["action"] == "start":
            if s.recorder is None and s.pending_recorder is not None and not s.pending_recorder.active:
                s.pending_recorder.start(s)
                s.recorder = s.pending_recorder
        elif s.recorder is not None:
            s.recorder.stop(s)
            s.recorder = None
    else:  # load is handled before the loop
        raise SceneError(f"{step.label()}: unexpected step")


def _pause_settled(bridge) -> None:
    """Pause and wait until Mesen reports paused (a bare PAUSE can race FRAME)."""
    bridge.pause()
    for _ in range(100):
        state = bridge.send_command("STATE").get("data", {})
        if isinstance(state, str):
            state = json.loads(state)
        if state.get("paused"):
            return
        time.sleep(0.02)
    raise RuntimeError("pause did not settle")


def _load_heavy_lock():
    agents_dir = str(REPO / "Scripts" / "Agents")
    if agents_dir not in sys.path:
        sys.path.insert(0, agents_dir)
    import heavy_lock
    return heavy_lock


class RunCapExceeded(BaseException):
    """The lane's run cap ran out. BaseException so a step's `except Exception`
    cannot swallow it; the caller's finally stops this run's Mesen and releases."""


def _acquire_lane_lock(owner: str, purpose: str, lane: str, wait: float = 0,
                       max_run: float | None = None, log=None):
    """Wait in line for `lane`, then arm the lane's run cap on this process.
    Returns (heavy_lock, token, slot, disarm); call disarm() first in the finally."""
    heavy_lock = _load_heavy_lock()
    cap, note = heavy_lock.run_cap(lane, 0, max_run)
    try:
        token = heavy_lock.acquire(owner, purpose, pid=os.getpid(), wait=wait, poll=heavy_lock.QUEUE_POLL,
                                   lane=lane, log=log, max_run=cap if cap > 0 else None)
    except heavy_lock.InsufficientDiskSpaceError as exc:
        raise DiskSpaceError(str(exc)) from exc
    if token is None:
        raise LockBusyError(
            f"{lane} lock is busy; not starting Mesen "
            f"(python3 Scripts/Agents/heavy_lock.py queue --lane {lane})"
        )
    slot = next(
        p for p in heavy_lock.slot_paths(lane=lane)
        if (heavy_lock.read_owner(p) or {}).get("token") == token
    )
    return heavy_lock, token, slot, _arm_run_cap(cap, lane, note, log)


def _arm_run_cap(cap: float, lane: str, note: str | None, log):
    """SIGALRM after `cap` seconds raises RunCapExceeded in this (main) thread."""
    import threading
    if cap <= 0 or threading.current_thread() is not threading.main_thread():
        return lambda: None
    if note and log:
        log(note)

    def expire(_signum, _frame):
        if log:
            log(f"run cap {cap:g}s reached: stopping this run's Mesen and releasing the {lane} lock")
        raise RunCapExceeded(f"{lane} run cap {cap:g}s reached")

    saved = signal.signal(signal.SIGALRM, expire)
    signal.setitimer(signal.ITIMER_REAL, cap)

    def disarm():
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, saved)
    return disarm


def _wram_sha256(session: SceneSession) -> str:
    wram = hashlib.sha256()
    for offset in range(0, 0x20000, 0x4000):
        wram.update(session.block(0x7E0000 + offset, 0x4000))
    return wram.hexdigest()


def _run_detectors(
    session: SceneSession,
    scene: Scene,
    before_mask: int,
    bridge,
    work: Path,
    shot: bytes | None,
) -> list[dict]:
    findings: list[dict] = []
    probe = {
        "module": session.last["module"],
        "submodule": session.last["submodule"],
        "011C": session.r8(0x7E011C),
        "0095": session.r8(0x7E0095),
        "004B": session.r8(0x7E004B),
        "0FFC": session.r8(0x7E0FFC),
    }
    findings.append(detectors.camera_mosaic_invariants(probe))

    bright = session.r8(0x7E0013)
    if shot or (probe["module"] in detectors.PLAYABLE_MODULES and probe["submodule"] == 0 and bright == 0x0F):
        findings.append(detectors.black_bar_detector(shot or b""))

    # Check movement stalls per contiguous directional walk_to / hold segment (>= 4 frames).
    stuck_results: list[dict] = []
    idx = 0
    trace = session.trace
    while idx < len(trace):
        row = trace[idx]
        if row["kind"] not in ("walk_to", "hold"):
            idx += 1
            continue
        phase = row["phase"]
        end = idx
        while end + 1 < len(trace) and trace[end + 1]["phase"] == phase:
            end += 1
        segment = trace[idx:end + 1]
        dir_frames = sum(
            r["frames"] for r in segment
            if detectors._split_buttons(r["button"]) & detectors.DIRECTION_BUTTONS
        )
        if dir_frames >= 4 and len(segment) >= 2:
            res = detectors.stuck_movement_detector(
                [(r["x"], r["y"]) for r in segment],
                [r["button"] for r in segment],
            )
            stuck_results.append(res)
        idx = end + 1
    if stuck_results:
        failed_stuck = [r for r in stuck_results if r["anomaly"]]
        findings.append(failed_stuck[0] if failed_stuck else stuck_results[0])

    oam = bridge.read_block(0, 544, "SnesSpriteRam")
    cgram = bridge.read_block(0, 512, "SnesCgRam")
    if oam or cgram:
        findings.append(detectors.sprite_palette_oob_detector({
            "oam": bytes(oam) if oam else None,
            "cgram": bytes(cgram) if cgram else None,
        }))
    if oam:
        link_xy = (promo.signed16(session.last["sx"]), promo.signed16(session.last["sy"]))
        findings.append(detectors.oam_hole_detector(bytes(oam), link_screen_xy=link_xy))
        cursors = session.block(qa_pixel_inspector.OAM_REGION_B_CURSOR_ADDR, 4)
        findings.append(detectors.oam_overflow_detector(
            bytes(oam),
            oam_region_b_cursor=cursors[0] | (cursors[1] << 8),
            oam_region_c_cursor=cursors[2] | (cursors[3] << 8),
        ))

    touched_mask = any(
        step.kind == "poke" and any(addr == 0x7E02B2 for addr, _, _ in step.args["writes"])
        for step in scene.steps[1:]
    )
    if not touched_mask:
        after_mask = session.r8(0x7E02B2)
        findings.append(detectors.minish_form_retention_detector(before_mask, after_mask, expected_preserved=True))

    anomalies = [r for r in findings if r["anomaly"]]
    if anomalies:
        reason = "; ".join(r["reason"] for r in anomalies if r.get("reason"))
        repro_path = work / f"{scene.name}.repro.json"
        detectors.emit_scene_repro(
            f"{scene.name}-repro",
            scene.load.args,
            scene.steps[1:],
            reason,
            repro_path,
        )
        raise SceneFailed(f"detector anomaly: {reason} (repro: {repro_path})")
    return findings


def _execute_scene(
    scene: Scene,
    *,
    work: Path,
    rom: Path,
    rom_sha256: str,
    sha1: str,
    mesen: PrivateMesen,
    bridge,
    slot: Path,
    owner: str,
    record: Path | None = None,
    record_scale: int = 3,
    record_mode: str = "auto",
    profile_cpu: bool = False,
    mlb_path: Path | None = None,
    pixel_audit: bool = False,
    oam_monitor: bool = False,
    telemetry_every: int = 1,
    checkpoint_bank: checkpoints.CheckpointBank | None = None,
    run_detectors_flag: bool = False,
    need_reset: bool = False,
    allow_stop_mesen_on_record: bool = True,
    log=print,
) -> dict:
    load = scene.load
    if load is None:
        raise SceneError("the first step must be load (srm or state)")
    work.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    result = {
        "scene": scene.name,
        "scene_file": str(scene.path),
        "rom": str(rom),
        "rom_sha256": rom_sha256,
        "work": str(work),
        "passed": False,
        "boot_mode": None,
        "checkpoint_used": None,
        "checkpoint_saved": None,
        "detectors": [],
        "duration_ms": 0.0,
    }
    session = None
    try:
        args = SimpleNamespace(
            socket=mesen.socket,
            pid=mesen.pid,
            status_file=mesen.status,
            owner_file=slot / "owner",
            owner=owner,
            rom_sha1=sha1,
            output=work,
        )
        session = SceneSession(args, bridge, work / "frames.jsonl")
        session.rom_bytes = Path(rom).read_bytes()  # ow_walk_to reads Tile16/Tile8 tables
        session.rom_path = Path(rom)  # ow_walk_to resolves those tables from the .sym beside it
        session.ow_tables = None
        session.pending_recorder = None
        session.watch = scene.watch or {}
        session.promo = scene.promo or promo.PromoConfig()
        session.need_foes = bool(session.promo.foe_buffer)
        session.scene_records = scene.uses_record()
        if record is not None or scene.uses_record():
            mp4 = Path(record).resolve() if record is not None else work / f"{scene.name}.mp4"
            session.pending_recorder = make_recorder(work, mp4, scale=record_scale, mode=record_mode)
        if profile_cpu:
            sym_tbl = (
                qa_cpu_profiler.SymbolTable.from_paths(mlb_path)
                if mlb_path is not None
                else qa_cpu_profiler.SymbolTable.discover(rom_path=rom, repo_root=REPO)
            )
            session.cpu_profiler = qa_cpu_profiler.CpuProfiler(symbols=sym_tbl)
        if oam_monitor or pixel_audit:
            session.oam_monitor = qa_item_actions.OamMonitor()
        if pixel_audit:
            session.pixel_inspector = qa_pixel_inspector.VideoPixelInspector()
            if session.pending_recorder is not None:
                session.telemetry_recorder = qa_pixel_inspector.TelemetryRecorder(work / "telemetry.jsonl")
                session.telemetry_every = max(1, int(telemetry_every))
        session.check_owner()

        if "state" in load.args:
            state_path = Path(load.args["state"])
            savestate_guard.require_matching_savestate(
                state_path,
                rom_path=rom,
                rom_sha256=rom_sha256,
                rom_sha1=sha1,
            )
            require(bridge.load_state(path=str(state_path)), f"load_state failed: {state_path}")
            _pause_settled(bridge)
            session.snap()
            result["boot_mode"] = "load_state"
            _apply_fixtures(session, load.args["fixtures"])
            session.neutral(2)
            if "entrance" in load.args:
                _load_entrance(session, load.args["entrance"])
        else:
            entry = None
            load_ckpt_name = checkpoints.checkpoint_name_for_load(load.args) if checkpoint_bank is not None else None
            if checkpoint_bank is not None and load_ckpt_name is not None:
                entry, reason = checkpoint_bank.explain_lookup(rom_sha256, load_ckpt_name)
                if entry is None and scene.name != load_ckpt_name:
                    alt_entry, alt_reason = checkpoint_bank.explain_lookup(rom_sha256, scene.name)
                    if alt_entry is not None:
                        entry, reason = alt_entry, alt_reason
                    elif reason == "missing" and alt_reason != "missing":
                        reason = alt_reason
                if entry is None and reason != "missing":
                    log(f"checkpoint {load_ckpt_name} miss ({reason}); using RESET/cold-boot fallback")

            if entry is not None:
                savestate_guard.require_matching_savestate(
                    entry.mss_path,
                    rom_path=rom,
                    rom_sha256=rom_sha256,
                    rom_sha1=sha1,
                )
                require(bridge.load_state(path=str(entry.mss_path)), f"LOAD_STATE failed: {entry.mss_path}")
                bridge.pause()
                session.snap()
                result["boot_mode"] = "checkpoint"
                result["checkpoint_used"] = entry.name
            else:
                if need_reset:
                    seed_srm = load.args.get("srm")
                    if seed_srm is not None and Path(seed_srm).is_file():
                        srm_bytes = Path(seed_srm).read_bytes()
                        require(len(srm_bytes) == 8192, f"{seed_srm}: expected an 8192-byte SRM")
                        (mesen.profile / "Saves" / "scene.srm").write_bytes(srm_bytes)
                        bridge.write_block(0, srm_bytes, memtype="SnesSaveRam")
                    require(bridge.reset(), "Mesen RESET failed")
                    bridge.pause()
                    _cold_boot(session, after_reset=True)
                    result["boot_mode"] = "reset_cold_boot"
                else:
                    _cold_boot(session, after_reset=False)
                    result["boot_mode"] = "cold_boot"
                _apply_fixtures(session, load.args["fixtures"])
                session.neutral(2)
                if "entrance" in load.args:
                    _load_entrance(session, load.args["entrance"])
                if checkpoint_bank is not None and load_ckpt_name is not None:
                    tmp_mss = work / f".earn-{load_ckpt_name}.mss"
                    wram_sha = _wram_sha256(session)
                    if bridge.save_state(path=str(tmp_mss)) and tmp_mss.is_file() and tmp_mss.stat().st_size > 0:
                        checkpoint_bank.save(
                            rom_sha256,
                            load_ckpt_name,
                            mss_src=tmp_mss,
                            area=session.r8(0x7E008A),
                            room=session.last["room"],
                            game_state=session.r8(0x7EF3C5),
                            wram_sha256=wram_sha,
                            extra={"scene": scene.name},
                        )
                        tmp_mss.unlink(missing_ok=True)
                        result["checkpoint_saved"] = load_ckpt_name

        before_mask = session.r8(0x7E02B2)
        if record is not None and not scene.uses_record():
            session.pending_recorder.start(session)  # --record alone: everything after load
            session.recorder = session.pending_recorder
        start = dict(session.last)
        result["start"] = start
        if start["module"] == 7 and start["indoors"]:
            # Diagnostic: the live collision layer the first walk_to will plan on.
            base = pathfind.colmap_address(start["layer"])
            (work / "colmap-start.bin").write_bytes(session.block(base, pathfind.LAYER_SIZE))
            result["start_colmap"] = f"{base:06X}"

        for step in scene.steps[1:]:
            session.phase = step.label()
            session.step_kind = step.kind
            before = dict(session.last)
            log(f"{step.label()}: {step.args if step.kind not in ('wait_until', 'check') else step.args['label']}")
            _run_step(session, step)
            session.result["steps"].append({
                "step": step.index,
                "kind": step.kind,
                "before": before,
                "after": dict(session.last),
            })

        if session.recorder is not None:  # no "record stop": capture ran to the end
            session.recorder.stop(session)
            session.recorder = None

        result["promo"] = session.pstats.report()
        limit = session.promo.max_offscreen_frames
        if limit is not None and session.pstats.offscreen_frames > limit:
            raise SceneFailed(f"promo: Link left the safe area {session.promo.safe_area} for "
                              f"{session.pstats.offscreen_frames} frames (limit {limit}); first "
                              f"{session.pstats.first_offscreen}")
        wram_hex = _wram_sha256(session)
        shot = bridge.screenshot()
        if shot:
            (work / "final.png").write_bytes(shot)
        result.update(final=session.last, frame_count=session.frame_count, wram_sha256=wram_hex)
        if run_detectors_flag:
            try:
                result["detectors"] = _run_detectors(session, scene, before_mask, bridge, work, shot)
            except SceneFailed:
                repro_candidate = work / f"{scene.name}.repro.json"
                if repro_candidate.is_file():
                    result["repro_path"] = str(repro_candidate)
                raise

        if session.pending_recorder is not None:
            if allow_stop_mesen_on_record:
                mesen.stop()  # the AVI/WAV are closed by record stop; check and mux them offline
            result["record"] = session.pending_recorder.finish()

        if session.telemetry_recorder is not None:
            session.telemetry_recorder.close()
        if session.cpu_profiler is not None:
            cpu_json, cpu_md = session.cpu_profiler.write_reports(work)
            result["cpu_profile"] = {
                "json": str(cpu_json),
                "md": str(cpu_md),
                "summary": session.cpu_profiler.report(include_timeline=False)["summary"],
            }
        if session.oam_monitor is not None:
            result["oam_monitor"] = session.oam_monitor.report()
        if session.pixel_inspector is not None:
            video_src = None
            if session.pending_recorder is not None:
                avi_cand = getattr(session.pending_recorder, "avi", None)
                if avi_cand is not None and Path(avi_cand).is_file():
                    video_src = Path(avi_cand)
                elif session.pending_recorder.mp4.is_file():
                    video_src = session.pending_recorder.mp4
            if video_src is not None and (work / "telemetry.jsonl").is_file():
                pa_rep = qa_pixel_inspector.audit_video_with_telemetry(
                    video_src,
                    work / "telemetry.jsonl",
                    work,
                    inspector=session.pixel_inspector,
                )
            else:
                pa_rep = session.pixel_inspector.write_reports(work)
            result["pixel_audit"] = {
                "passed": pa_rep["passed"],
                "json": pa_rep["json_path"],
                "md": pa_rep["md_path"],
                "summary": pa_rep["summary"],
                "contact_sheets": pa_rep.get("contact_sheets", []),
            }
        result["passed"] = True
        return result
    finally:
        result["duration_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
        if session is not None:
            result.update(
                checks=session.result["checks"],
                steps=session.result["steps"],
                walks=session.result["walks"],
                writes=session.result["writes"],
                fights=session.result.get("fights", []),
                actions=session.result.get("actions", []),
            )
            result.setdefault("promo", session.pstats.report())
            if session.telemetry_recorder is not None:
                try:
                    session.telemetry_recorder.close()
                except BaseException:  # noqa: BLE001
                    pass
            if session.cpu_profiler is not None and "cpu_profile" not in result:
                try:
                    cpu_json, cpu_md = session.cpu_profiler.write_reports(work)
                    result["cpu_profile"] = {
                        "json": str(cpu_json),
                        "md": str(cpu_md),
                        "summary": session.cpu_profiler.report(include_timeline=False)["summary"],
                    }
                except BaseException:  # noqa: BLE001
                    pass
            if session.oam_monitor is not None and "oam_monitor" not in result:
                result["oam_monitor"] = session.oam_monitor.report()
            try:
                session.input("")
            except BaseException:  # noqa: BLE001 - cleanup must continue
                pass
            if session.pending_recorder is not None:
                try:
                    session.pending_recorder.stop(session)  # failed mid-take: close the AVI/WAV
                except BaseException as error:  # noqa: BLE001 - cleanup must continue
                    result["record_stop_error"] = str(error)
                result.setdefault("record", session.pending_recorder.report)
            session.log.close()
        (work / "result.json").write_text(json.dumps(result, indent=2, default=str) + "\n")


def run_scene(
    scene: Scene,
    rom: Path,
    out: Path | None = None,
    record: Path | None = None,
    log=print,
    *,
    lane: str = "mesen",
    detectors: bool = False,
    wait: float = 0,
    max_run: float | None = None,
    record_scale: int = 3,
    record_mode: str = "auto",
    profile_cpu: bool = False,
    mlb_path: Path | None = None,
    pixel_audit: bool = False,
    oam_monitor: bool = False,
    telemetry_every: int = 1,
):
    """Run `scene` on a copy of `rom`. Returns the result dict; raises SceneFailed on a failed check."""
    load = scene.load
    if load is None:
        raise SceneError("the first step must be load (srm or state)")
    rom = Path(rom).resolve()
    require(rom.is_file(), f"ROM not found: {rom}")
    rom_sha256 = hashlib.sha256(rom.read_bytes()).hexdigest()
    work = Path(out).resolve() if out else Path(tempfile.mkdtemp(prefix=f"oos-scene-{scene.name}-"))
    work.mkdir(parents=True, exist_ok=True)
    owner = f"scene-director-{os.getpid()}"
    heavy_lock, token, slot, disarm = _acquire_lane_lock(owner, f"scene {scene.name}", lane,
                                                         wait=wait, max_run=max_run, log=log)
    mesen = None
    try:
        mesen = PrivateMesen(rom, work, load.args.get("srm"), owner)
        mesen.launch()
        bridge, sha1 = _connect(mesen)
        return _execute_scene(
            scene,
            work=work,
            rom=rom,
            rom_sha256=rom_sha256,
            sha1=sha1,
            mesen=mesen,
            bridge=bridge,
            slot=slot,
            owner=owner,
            record=record,
            record_scale=record_scale,
            record_mode=record_mode,
            profile_cpu=profile_cpu,
            mlb_path=mlb_path,
            pixel_audit=pixel_audit,
            oam_monitor=oam_monitor,
            telemetry_every=telemetry_every,
            checkpoint_bank=None,
            run_detectors_flag=detectors,
            need_reset=False,
            allow_stop_mesen_on_record=True,
            log=log,
        )
    finally:
        disarm()
        try:
            if mesen is not None:
                mesen.stop()
        finally:
            heavy_lock.release(token, lane=lane)


def run_batch(
    scenes: list[Scene],
    rom: Path,
    *,
    checkpoints_dir: Path | None = None,
    detectors: bool = False,
    out: Path | None = None,
    lane: str = "mesen",
    log=print,
    wait: float = 0,
    max_run: float | None = None,
) -> dict:
    """Run multiple scenes against ONE persistent headless Mesen2 session under one lock lease."""
    if not scenes:
        raise SceneError("batch requires at least one scene")
    for scene in scenes:
        if scene.load is None:
            raise SceneError(f"{scene.path}: the first step must be load (srm or state)")
    rom = Path(rom).resolve()
    require(rom.is_file(), f"ROM not found: {rom}")
    rom_sha256 = hashlib.sha256(rom.read_bytes()).hexdigest()
    work = Path(out).resolve() if out else Path(tempfile.mkdtemp(prefix="oos-scene-batch-"))
    work.mkdir(parents=True, exist_ok=True)
    bank = checkpoints.CheckpointBank(Path(checkpoints_dir).resolve()) if checkpoints_dir is not None else None

    owner = f"scene-batch-{os.getpid()}"
    heavy_lock, token, slot, disarm = _acquire_lane_lock(owner, f"scene-batch ({len(scenes)} scenes)", lane,
                                                         wait=wait, max_run=max_run, log=log)
    mesen = None
    batch_t0 = time.monotonic()
    per_scene: list[dict] = []
    try:
        seed_srm = scenes[0].load.args.get("srm")
        mesen = PrivateMesen(rom, work, seed_srm, owner)
        mesen.launch()
        bridge, sha1 = _connect(mesen)

        for idx, scene in enumerate(scenes):
            slug = re.sub(r"[^A-Za-z0-9._-]+", "_", scene.name).strip("_") or f"scene-{idx}"
            scene_work = work / f"{idx:02d}-{slug}"
            scene_t0 = time.monotonic()
            try:
                res = _execute_scene(
                    scene,
                    work=scene_work,
                    rom=rom,
                    rom_sha256=rom_sha256,
                    sha1=sha1,
                    mesen=mesen,
                    bridge=bridge,
                    slot=slot,
                    owner=owner,
                    record=None,
                    checkpoint_bank=bank,
                    run_detectors_flag=detectors,
                    need_reset=(idx > 0),
                    allow_stop_mesen_on_record=False,
                    log=log,
                )
                per_scene.append({
                    "index": idx,
                    "scene": res["scene"],
                    "scene_file": res["scene_file"],
                    "passed": True,
                    "duration_ms": res["duration_ms"],
                    "boot_mode": res.get("boot_mode"),
                    "checkpoint": res.get("checkpoint_used") or res.get("checkpoint_saved"),
                    "frame_count": res.get("frame_count"),
                    "wram_sha256": res.get("wram_sha256"),
                    "work": res["work"],
                    "detectors": res.get("detectors", []),
                })
            except Exception as error:  # noqa: BLE001 - record per-scene failure and continue batch
                saved_result = {}
                result_file = scene_work / "result.json"
                if result_file.is_file():
                    try:
                        saved_result = json.loads(result_file.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        saved_result = {}
                per_scene.append({
                    "index": idx,
                    "scene": scene.name,
                    "scene_file": str(scene.path),
                    "passed": False,
                    "duration_ms": saved_result.get("duration_ms") or round((time.monotonic() - scene_t0) * 1000.0, 2),
                    "boot_mode": saved_result.get("boot_mode"),
                    "checkpoint": saved_result.get("checkpoint_used") or saved_result.get("checkpoint_saved"),
                    "work": str(scene_work),
                    "repro_path": saved_result.get("repro_path"),
                    "error": f"{type(error).__name__}: {error}",
                })

        passed_count = sum(1 for item in per_scene if item["passed"])
        failed_count = len(per_scene) - passed_count
        batch_result = {
            "mode": "batch",
            "lane": lane,
            "rom": str(rom),
            "rom_sha256": rom_sha256,
            "checkpoints_dir": str(bank.root) if bank is not None else None,
            "detectors_enabled": bool(detectors),
            "total": len(scenes),
            "passed_count": passed_count,
            "failed_count": failed_count,
            "passed": failed_count == 0,
            "duration_ms": round((time.monotonic() - batch_t0) * 1000.0, 2),
            "work": str(work),
            "results": per_scene,
        }
        (work / "batch_result.json").write_text(json.dumps(batch_result, indent=2, default=str) + "\n")
        return batch_result
    finally:
        disarm()
        try:
            if mesen is not None:
                mesen.stop()
        finally:
            heavy_lock.release(token, lane=lane)
