#!/usr/bin/env python3
"""Deterministic promo capture engine for Oracle of Secrets Beta 1+.

Provides a bridge-agnostic ``PromoDriver`` that separates offline validation,
controller choreography, and live headless Mesen2 execution:

- Never touches live ``.yazeproj``, shared ``Roms/``, ``DevBuilds/``, or
  ``oos-rc-play`` sockets.
- Never acquires ``/tmp/oos-heavy.lock/`` during ``--list``, ``--check``,
  ``--plan``, or offline unit tests.
- Inside ``NativeSessionRunner`` (explicit ``--execute`` only), copies the input
  ROM/SRM into an isolated temporary ``run_dir`` before launching headless
  Mesen2-OOS via ``NativeSession`` with ``RamPowerOnState=AllZeros``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Callable, Protocol, runtime_checkable

try:
    from PIL import Image
except ImportError:  # pragma: no cover - optional when only running non-image checks
    Image = None  # type: ignore[assignment]


REPO_ROOT = Path(__file__).resolve().parents[2]
NATIVE_SCREEN_SIZE = (256, 224)
MIN_MEAN_AUDIO_DB = -60.0
AV_SYNC_TOLERANCE_SEC = 0.1
BOOT_ALIGN_FRAME = 60

DEFAULT_STUDIO_PATH = Path(
    os.environ.get("OOS_MESEN_STUDIO")
    or Path.home()
    / ".context/projects/oracle-of-secrets/scratchpad/handoffs/promo_capture_2026-10-26/"
    "capture-host-recovery/source/tools/studio/mesen_studio.py"
)

# Paths that promo tools must NEVER write to or launch directly against.
FORBIDDEN_LIVE_MARKERS = (
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj",
    "/Users/scawful/src/hobby/oracle-of-secrets/Roms",
    "/Users/scawful/src/hobby/oracle-of-secrets/DevBuilds",
    "/Users/scawful/src/hobby/oracle-of-secrets/Master",
)
FORBIDDEN_SOCKET_MARKER = "oos-rc-play"


class PromoGuardrailError(RuntimeError):
    """Raised when an operation violates workspace, ROM, or socket safety rails."""


class PromoExecutionError(RuntimeError):
    """Raised when a capture recipe invariant or bridge step fails."""


class Wram:
    """Source-grounded WRAM addresses (Core/ram.asm, Masks/*.asm, Tests/native/*.py)."""

    MODULE = 0x7E0010
    SUBMODULE = 0x7E0011
    BRIGHTNESS = 0x7E0013
    INDOORS = 0x7E001B
    LINK_Y = 0x7E0020
    LINK_X = 0x7E0022
    LINK_Z = 0x7E0024
    LINK_DIR = 0x7E002F  # 0=Up, 2=Down, 4=Left, 6=Right
    ITEM_FLAGS = 0x7E003A
    SWORD_STATE = 0x7E003C
    RECOIL = 0x7E0046
    LINK_STATE = 0x7E005D  # 0=ground, 4=swim/boat
    SPINTIME = 0x7E0079  # 0x30 (48f) charged, 0x40 cap
    OVERWORLD_AREA = 0x7E008A
    ROOM = 0x7E00A0
    LINK_GFX = 0x7E00BC
    BG1H = 0x7E00E2
    BG1V = 0x7E00E8
    LINK_LAYER = 0x7E00EE

    MENU_PAGE = 0x7E0200
    Y_ITEM = 0x7E0202
    CURRENT_MASK = 0x7E02B2  # 0=Hylian, 6=Zora, 8=Garo, 9=Horse
    RECOVERY = 0x7E031F
    SWIM_ACTIVE = 0x7E0345
    CARRYING = 0x7E0308
    DAMAGE_QUEUE = 0x7E0373
    LINK_LOCKED = 0x7E037A

    # Ancillas (0..9)
    ANCILLA_KIND = 0x7E0C4A  # 0x07=Bomb, 0x09=Arrow, 0x0D=SpinSpark, 0x2B=SpinSparkles

    # Sprite slots (0..15)
    SPR_Y_LO = 0x7E0D00
    SPR_X_LO = 0x7E0D10
    SPR_Y_HI = 0x7E0D20
    SPR_X_HI = 0x7E0D30
    SPR_ACTION = 0x7E0D80
    SPR_FRAME = 0x7E0D90
    SPR_MISCA = 0x7E0DA0
    SPR_STATE = 0x7E0DD0  # 0=dead/empty, 8=prep, 9=active
    SPR_TYPE = 0x7E0E20
    SPR_SUBTYPE = 0x7E0E30
    SPR_HP = 0x7E0E50
    SPR_PAUSE = 0x7E0EA0
    SPR_IFRAME = 0x7E0EF0

    # Epona horse runtime (Masks/horse_form.asm + mesen2_client_lib/horse_ride.py)
    HORSE_MARKER = 0x7E1EDE
    HORSE_STATE = 0x7E1EE0
    HORSE_JUMP_Z = 0x7E1EE4
    HORSE_FRAME = 0x7E1EE6
    HORSE_UPLOADED = 0x7E1EE7
    HORSE_NPC_ACTIVE = 0x7E1EE8
    HORSE_HAS_ANCHOR = 0x7E1EED
    HORSE_ANCHOR_X = 0x7E1EF8
    HORSE_ANCHOR_Y = 0x7E1EFA
    HORSE_INTERACT_DELAY = 0x7E1EFD
    HORSE_ANCHOR_AREA = 0x7E1EFE
    HORSE_SPUR_TIMER = 0x7F5672

    # King of Red Lions runtime (Masks/korl_mount.asm)
    KORL_MOUNTED = 0x7FF3D4
    KORL_SAIL_ACTIVE = 0x7FF3D5
    KORL_FRAME = 0x7FF3D6
    KORL_UPLOADED_FRAME = 0x7FF3D7
    KORL_PAL_LOADED = 0x7FF3D8
    KORL_ANIM_TIMER = 0x7FF3D9
    KORL_COOLDOWN = 0x7FF3DA
    KORL_HAS_ANCHOR = 0x7FF3DB
    KORL_ANCHOR_AREA = 0x7FF3DC
    KORL_ANCHOR_DIR = 0x7FF3DD
    KORL_ANCHOR_X = 0x7FF3DE
    KORL_ANCHOR_Y = 0x7FF3E0
    KORL_MARKER = 0x7FF3E2
    KORL_MAGIC_MARKER = 0x4B4C
    KORL_LAST_WATER_X = 0x7FF3E4
    KORL_LAST_WATER_Y = 0x7FF3E6
    KORL_DOCK_STATE = 0x7FF3EC
    KORL_DOCK_CLEAR = 0x7FF3F0

    # Overworld Time/Weather
    TIME_HOURS = 0x7EE000
    TIME_MINUTES = 0x7EE001
    TIME_SPEED = 0x7EE002
    WEATHER = 0x7EE00E


class Sram:
    """Source-grounded SRAM mirror ($7EF000..$7EF4FF)."""

    BOW = 0x7EF340
    BOMBS = 0x7EF343
    SHIELD = 0x7EF35A
    SWORD = 0x7EF359
    MAX_HP = 0x7EF36C
    HP = 0x7EF36D
    MAGIC = 0x7EF36E
    ARROWS = 0x7EF377
    ABILITY_FLAGS = 0x7EF379
    BOUND_MASK = 0x7EF3A8
    GAMESTATE = 0x7EF3C5
    STORY2 = 0x7EF3C6  # bit 7 ($80) = storm/intro weather flag
    SIDEQUEST2 = 0x7EF3D8  # bit 0 = RanchGirl cured
    KORL_UNLOCKED = 0x7EF439  # bit 0 = King of Red Lions unlocked


DIR_DELTAS = {
    0: (0, -1),  # Up
    2: (0, 1),   # Down
    4: (-1, 0),  # Left
    6: (1, 0),   # Right
}
DIR_NAMES = {0: "Up", 2: "Down", 4: "Left", 6: "Right"}


@runtime_checkable
class PromoBridgeProtocol(Protocol):
    """Minimal subset of MesenBridge required by PromoDriver."""

    def get_state(self) -> dict[str, Any]: ...
    def get_rom_info(self) -> dict[str, Any]: ...
    def read_memory(self, address: int, memtype: str | None = None) -> int: ...
    def read_memory16(self, address: int, memtype: str | None = None) -> int: ...
    def read_block(self, address: int, length: int, memtype: str | None = None) -> bytes: ...
    def write_memory(self, address: int, value: int, memtype: str | None = None) -> bool: ...
    def write_memory16(self, address: int, value: int, memtype: str | None = None) -> bool: ...
    def send_command(self, cmd: str, params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]: ...
    def screenshot(self) -> bytes | None: ...


def validate_socket_target(socket_path: str | Path | None) -> None:
    """Refuse connecting to scawful's interactive ``oos-rc-play`` session."""
    if socket_path is None:
        return
    raw = str(socket_path)
    if FORBIDDEN_SOCKET_MARKER in raw:
        raise PromoGuardrailError(f"Refusing forbidden playtest socket target: {raw}")


def validate_isolated_output_path(path: Path) -> Path:
    """Ensure no file writes occur inside live .yazeproj, shared Roms, or DevBuilds."""
    resolved = str(Path(path).expanduser().resolve())
    for marker in FORBIDDEN_LIVE_MARKERS:
        if resolved == marker or resolved.startswith(marker + "/"):
            raise PromoGuardrailError(
                f"Refusing write/output inside protected shared path: {resolved}"
            )
    return Path(path)


def validate_isolated_rom_input(path: Path, allow_readonly_copy_source: bool = False) -> Path:
    """Validate ROM source path; execute always copies into an isolated temp run_dir."""
    rom_path = Path(path).expanduser().resolve()
    if not rom_path.is_file():
        raise PromoGuardrailError(f"ROM not found: {rom_path}")
    if not allow_readonly_copy_source:
        validate_isolated_output_path(rom_path)
    return rom_path


def detect_black_margins_image(img: Any, threshold: int = 8) -> tuple[int, int, int, int]:
    """Return non-black content bbox ``(x, y, w, h)`` for a Pillow Image without numpy."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    pixels = rgb.load()

    def row_active(y: int) -> bool:
        for x in range(w):
            r, g, b = pixels[x, y]
            if r > threshold or g > threshold or b > threshold:
                return True
        return False

    def col_active(x: int, top: int, bottom: int) -> bool:
        for y in range(top, bottom + 1):
            r, g, b = pixels[x, y]
            if r > threshold or g > threshold or b > threshold:
                return True
        return False

    top = 0
    while top < h and not row_active(top):
        top += 1
    if top == h:
        return (0, 0, w, h)

    bottom = h - 1
    while bottom > top and not row_active(bottom):
        bottom -= 1

    left = 0
    while left < w and not col_active(left, top, bottom):
        left += 1

    right = w - 1
    while right > left and not col_active(right, top, bottom):
        right -= 1

    return (left, top, right - left + 1, bottom - top + 1)


def trim_black_borders_png(path: Path, threshold: int = 8) -> tuple[int, int, int, int]:
    """Crop black overscan bands in place if present and return ``(x, y, w, h)``."""
    if Image is None:
        raise RuntimeError("Pillow (PIL) is required to inspect/crop PNG frames")
    with Image.open(path) as img:
        w, h = img.size
        bbox = detect_black_margins_image(img, threshold=threshold)
        cx, cy, cw, ch = bbox
        if (cx, cy, cw, ch) != (0, 0, w, h) and cw >= 192 and ch >= 160:
            cropped = img.crop((cx, cy, cx + cw, cy + ch))
            cropped.save(path)
        return bbox


def _tool_path(name: str) -> str:
    return shutil.which(name) or f"/opt/homebrew/bin/{name}"


def _mean_volume_db(ffmpeg_stderr: str) -> float:
    for line in ffmpeg_stderr.splitlines():
        if "mean_volume:" in line:
            return float(line.split("mean_volume:")[1].split()[0])
    raise PromoExecutionError("ffmpeg volumedetect output missing mean_volume")


def export_avi_wav_to_mp4(
    avi_path: Path,
    wav_path: Path | None,
    mp4_path: Path,
    crop_bbox: tuple[int, int, int, int] = (0, 0, 256, 224),
    scale: int = 4,
) -> dict[str, Any]:
    """Mux raw AVI (and optional 48 kHz WAV) into 4x nearest-neighbor H.264/AAC MP4."""
    validate_isolated_output_path(mp4_path)
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _tool_path("ffmpeg")
    ffprobe = _tool_path("ffprobe")

    cx, cy, cw, ch = crop_bbox
    vf_parts = []
    if (cx, cy, cw, ch) != (0, 0, NATIVE_SCREEN_SIZE[0], NATIVE_SCREEN_SIZE[1]):
        vf_parts.append(f"crop={cw}:{ch}:{cx}:{cy}")
    vf_parts.append(f"scale={cw * scale}:{ch * scale}:flags=neighbor,format=yuv420p")
    vf = ",".join(vf_parts)

    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "warning", "-nostdin", "-i", str(avi_path)]
    if wav_path is not None and wav_path.is_file():
        cmd += ["-i", str(wav_path), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k",
                "-ar", "48000", "-ac", "2"]
    else:
        cmd += ["-map", "0:v:0", "-map", "0:a?", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
    cmd += [
        "-vf", vf,
        "-c:v", "libx264", "-preset", "slow", "-crf", "14",
        "-movflags", "+faststart", str(mp4_path),
    ]
    subprocess.run(cmd, check=True, timeout=900)

    probe_out = subprocess.check_output(
        [
            ffprobe, "-v", "error", "-count_frames",
            "-show_entries", "stream=codec_type,codec_name,width,height,nb_read_frames,duration",
            "-of", "json", str(mp4_path),
        ],
        text=True, timeout=60,
    )
    probe = json.loads(probe_out)
    v_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
    if v_stream is None:
        raise PromoExecutionError(f"Exported MP4 has no video stream: {mp4_path}")

    mean_db = None
    if a_stream is not None:
        vol = subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-i", str(mp4_path), "-map", "0:a:0",
             "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, timeout=120,
        )
        if vol.returncode == 0:
            mean_db = _mean_volume_db(vol.stderr)
            if mean_db <= MIN_MEAN_AUDIO_DB:
                raise PromoExecutionError(
                    f"Exported MP4 audio too quiet ({mean_db:.1f} dB <= {MIN_MEAN_AUDIO_DB:.1f} dB)"
                )

    return {
        "mp4": str(mp4_path),
        "width": int(v_stream["width"]),
        "height": int(v_stream["height"]),
        "frames": int(v_stream["nb_read_frames"]),
        "has_audio": a_stream is not None,
        "mean_volume_db": mean_db,
    }


def direction_toward(dx: int, dy: int) -> int:
    """Return cardinal Link facing byte (0=U, 2=D, 4=L, 6=R) toward delta."""
    if abs(dx) >= abs(dy):
        return 6 if dx >= 0 else 4
    return 2 if dy >= 0 else 0


def direction_button(dir_code: int) -> str:
    """Convert Link facing byte (0/2/4/6) into D-pad button name."""
    return DIR_NAMES.get(dir_code & 0x06, "Down")


def buttons_toward(dx: int, dy: int, deadzone: int = 2) -> list[str]:
    """Return D-pad buttons needed to close delta (supports diagonals)."""
    btns: list[str] = []
    if dx > deadzone:
        btns.append("Right")
    elif dx < -deadzone:
        btns.append("Left")
    if dy > deadzone:
        btns.append("Down")
    elif dy < -deadzone:
        btns.append("Up")
    return btns


@dataclass
class FrameLogEntry:
    frame: int
    buttons: str
    link_x: int
    link_y: int
    link_dir: int
    link_state: int
    area: int


class PromoDriver:
    """Deterministic controller & WRAM harness for promo clip scripts."""

    def __init__(
        self,
        bridge: PromoBridgeProtocol,
        *,
        socket_path: str | Path | None = None,
        studio_path: Path = DEFAULT_STUDIO_PATH,
        deadline_seconds: float = 300.0,
    ) -> None:
        validate_socket_target(socket_path)
        self.b = bridge
        self.socket_path = str(socket_path) if socket_path is not None else None
        self.studio_path = studio_path
        self.deadline = time.monotonic() + deadline_seconds
        self.frames_advanced = 0
        self.recorded_frames = 0
        self.recording_active = False
        self.history: list[FrameLogEntry] = []

    def r8(self, addr: int) -> int:
        return self.b.read_memory(addr) & 0xFF

    def r16(self, addr: int) -> int:
        return self.b.read_memory16(addr) & 0xFFFF

    def w8(self, addr: int, val: int) -> None:
        if not self.b.write_memory(addr, val & 0xFF):
            raise PromoExecutionError(f"write_memory failed at {addr:06X}={val:#04x}")

    def w16(self, addr: int, val: int) -> None:
        if not self.b.write_memory16(addr, val & 0xFFFF):
            raise PromoExecutionError(f"write_memory16 failed at {addr:06X}={val:#06x}")

    def link_xy(self) -> tuple[int, int]:
        return self.r16(Wram.LINK_X), self.r16(Wram.LINK_Y)

    def cam_xy(self) -> tuple[int, int]:
        return self.r16(Wram.BG1H), self.r16(Wram.BG1V)

    def link_dir(self) -> int:
        return self.r8(Wram.LINK_DIR)

    def ancilla_slots(self, kind: int) -> list[int]:
        return [i for i in range(10) if self.r8(Wram.ANCILLA_KIND + i) == kind]

    def set_input(self, buttons: str = "") -> None:
        resp = self.b.send_command("INPUT", {"buttons": buttons, "frames": "0", "player": "0"})
        if not resp.get("success", False):
            raise PromoExecutionError(f"INPUT rejected ({buttons!r}): {resp}")

    def advance(self, buttons: str = "", count: int = 2) -> None:
        if time.monotonic() > self.deadline:
            raise PromoExecutionError("PromoDriver deadline exceeded")
        count = max(1, int(count))
        self.set_input(buttons)
        resp = self.b.send_command("FRAME", {"count": str(count)})
        if not resp.get("success", False):
            raise PromoExecutionError(f"FRAME rejected (count={count}): {resp}")
        self.frames_advanced += count
        if self.recording_active:
            self.recorded_frames += count
        lx, ly = self.link_xy()
        self.history.append(
            FrameLogEntry(
                frame=self.frames_advanced,
                buttons=buttons,
                link_x=lx,
                link_y=ly,
                link_dir=self.link_dir(),
                link_state=self.r8(Wram.LINK_STATE),
                area=self.r8(Wram.OVERWORLD_AREA),
            )
        )

    def tap(self, button: str, hold_frames: int = 2, settle_frames: int = 3) -> None:
        self.advance("", 1)
        self.advance(button, hold_frames)
        if settle_frames > 0:
            self.advance("", settle_frames)

    def wait_until(
        self,
        predicate: Callable[[], bool],
        label: str,
        *,
        max_frames: int = 180,
        step: int = 2,
        buttons: str = "",
    ) -> None:
        elapsed = 0
        while elapsed < max_frames:
            if predicate():
                return
            chunk = min(step, max_frames - elapsed)
            self.advance(buttons, chunk)
            elapsed += chunk
        if not predicate():
            raise PromoExecutionError(f"Timed out waiting for: {label} ({max_frames}f)")

    def equip_y_item(self, item_id: int, max_steps: int = 24) -> None:
        """Equip Y-button item by genuine Start menu D-pad navigation."""
        if self.r8(Wram.Y_ITEM) == item_id:
            return
        self.tap("Start", hold_frames=2, settle_frames=6)
        self.wait_until(
            lambda: self.r8(Wram.MODULE) == 0x0E and self.r8(Wram.MENU_PAGE) == 4,
            "Items menu page ($0E/$04)",
            max_frames=120,
            step=2,
        )
        for _ in range(max_steps):
            if self.r8(Wram.Y_ITEM) == item_id:
                break
            self.tap("Right", hold_frames=2, settle_frames=5)
        else:
            raise PromoExecutionError(f"Item {item_id:#04x} unreachable on Start->Items grid")
        self.tap("Start", hold_frames=2, settle_frames=6)
        self.wait_until(
            lambda: self.r8(Wram.MODULE) in (7, 9) and self.r8(Wram.SUBMODULE) == 0,
            "Return to gameplay after menu equip",
            max_frames=120,
            step=2,
        )

    def equip_or_toggle_mask(self, mask_id: int) -> None:
        """Bind mask into $7EF3A8 if unbound, then toggle via controller R button."""
        if self.r8(Wram.CURRENT_MASK) == mask_id:
            return
        if self.r8(Sram.BOUND_MASK) != mask_id:
            # Bind slot index only when needed; R transformation itself runs natively.
            mask_to_slot = {6: 4, 8: 6, 9: 5}
            slot_val = mask_to_slot.get(mask_id, mask_id)
            self.w8(Sram.BOUND_MASK, slot_val)
        self.tap("R", hold_frames=2, settle_frames=6)
        self.wait_until(
            lambda: self.r8(Wram.CURRENT_MASK) == mask_id,
            f"Mask {mask_id:#04x} activation via R",
            max_frames=90,
            step=2,
        )

    def walk_to_point(
        self,
        target_x: int,
        target_y: int,
        *,
        tolerance: int = 8,
        max_frames: int = 240,
        step: int = 2,
        boost_button: str = "",
        stay_dry: bool = False,
        arena_bounds: tuple[int, int, int, int] | None = None,
        stop_condition: Callable[[], bool] | None = None,
    ) -> tuple[int, int]:
        """Walk toward ``(target_x, target_y)`` via D-pad while enforcing bounds."""
        elapsed = 0
        while elapsed < max_frames:
            if stop_condition is not None and stop_condition():
                break
            lx, ly = self.link_xy()
            if stay_dry and self.r8(Wram.LINK_STATE) == 4:
                raise PromoExecutionError(
                    f"Link entered water at ({lx}, {ly}) while stay_dry=True"
                )
            if arena_bounds is not None:
                xmin, xmax, ymin, ymax = arena_bounds
                if not (xmin <= lx <= xmax and ymin <= ly <= ymax):
                    raise PromoExecutionError(
                        f"Link left arena bounds {arena_bounds} at ({lx}, {ly})"
                    )
            dx = target_x - lx
            dy = target_y - ly
            if abs(dx) <= tolerance and abs(dy) <= tolerance:
                self.set_input("")
                return lx, ly
            btns = buttons_toward(dx, dy, deadzone=min(2, tolerance // 2))
            if boost_button:
                btns.append(boost_button)
            chunk = min(step, max_frames - elapsed)
            self.advance(",".join(btns), chunk)
            elapsed += chunk
        self.set_input("")
        return self.link_xy()

    def setup_overworld(
        self,
        area: int,
        link_x: int,
        link_y: int,
        dir_code: int = 2,
        *,
        game_state: int = 2,
        time_hours: int = 12,
        time_minutes: int = 0,
        clear_storm: bool = True,
        extra_writes: list[tuple[int, int, int]] | None = None,
    ) -> None:
        """Seed overworld area + position, wait for fade-in & brightness == $0F."""
        self.w8(Sram.GAMESTATE, game_state)
        self.w8(Wram.TIME_HOURS, time_hours)
        self.w8(Wram.TIME_MINUTES, time_minutes)
        self.w8(Wram.TIME_SPEED, 0)
        if clear_storm:
            self.w8(Sram.STORY2, self.r8(Sram.STORY2) & ~0x80)
            self.w8(Wram.WEATHER, 0)
        self.w8(Wram.INDOORS, 0)
        self.w8(Wram.OVERWORLD_AREA, area)
        self.w16(Wram.LINK_X, link_x)
        self.w16(Wram.LINK_Y, link_y)
        self.w8(Wram.LINK_DIR, dir_code & 0x06)
        if extra_writes:
            for addr, size, val in extra_writes:
                if size == 2:
                    self.w16(addr, val)
                else:
                    self.w8(addr, val)
        self.w8(Wram.SUBMODULE, 0)
        self.w8(Wram.MODULE, 0x08)
        self.advance("", 4)
        self.wait_until(
            lambda: self.r8(Wram.MODULE) == 0x09
            and self.r8(Wram.SUBMODULE) == 0
            and self.r8(Wram.BRIGHTNESS) == 0x0F,
            f"Overworld ${area:02X} gameplay ready",
            max_frames=360,
            step=4,
        )

    def start_recording(self, avi_path: Path) -> None:
        validate_isolated_output_path(avi_path)
        avi_path.parent.mkdir(parents=True, exist_ok=True)
        if self.socket_path and self.studio_path.is_file():
            subprocess.run(
                [sys.executable, str(self.studio_path), "--socket", self.socket_path,
                 "record", "start", str(avi_path), "--wav"],
                check=True, capture_output=True, text=True, timeout=15,
            )
        else:
            self.b.send_command("AVI_RECORD", {"path": str(avi_path), "codec": "zmbv", "compression": "1"})
        self.recording_active = True
        self.recorded_frames = 0

    def stop_recording(self) -> None:
        if not self.recording_active:
            return
        self.recording_active = False
        if self.socket_path and self.studio_path.is_file():
            subprocess.run(
                [sys.executable, str(self.studio_path), "--socket", self.socket_path,
                 "record", "stop"],
                check=True, capture_output=True, text=True, timeout=15,
            )
        else:
            self.b.send_command("AVI_STOP", {})


def _load_native_session_cls() -> Any:
    """Import NativeSession lazily only inside explicit live execution."""
    ns_path = REPO_ROOT / "Scripts" / "Agents" / "native_session.py"
    spec = importlib.util.spec_from_file_location("oos_native_session", ns_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.NativeSession


class NativeSessionRunner:
    """Owns heavy-lock + NativeSession launch ONLY for explicit post-b68 ``--execute``."""

    def __init__(self, rom_source: Path, out_dir: Path, srm_source: Path | None = None) -> None:
        self.rom_source = validate_isolated_rom_input(rom_source, allow_readonly_copy_source=True)
        self.out_dir = validate_isolated_output_path(out_dir)
        self.srm_source = srm_source

    def run(self, callback: Callable[[PromoDriver, Path], Any], *, owner: str = "promo-director") -> Any:
        NativeSession = _load_native_session_cls()
        self.out_dir.mkdir(parents=True, exist_ok=True)
        run_dir = self.out_dir / "session"
        run_dir.mkdir(parents=True, exist_ok=True)
        isolated_rom = run_dir / "isolated_promo.sfc"
        shutil.copy2(self.rom_source, isolated_rom)
        if self.srm_source and self.srm_source.is_file():
            shutil.copy2(self.srm_source, isolated_rom.with_suffix(".srm"))

        home_dir = run_dir / "mesen_home"
        home_dir.mkdir(parents=True, exist_ok=True)
        template_candidates = [
            Path.home() / "Documents" / "Mesen2" / "settings.json",
            Path.home() / "Library" / "Application Support" / "Mesen2" / "settings.json",
            Path.home() / ".config" / "Mesen2" / "settings.json",
            Path.home()
            / ".context/projects/oracle-of-secrets/scratchpad/handoffs/quest_collectibles_2026-10-18/"
            "spacing/profile/settings.json",
        ]
        template = next((p for p in template_candidates if p.is_file()), None)
        cfg = json.loads(template.read_text()) if template else {"Input": {}, "Preferences": {}}
        cfg.setdefault("Audio", {}).update(
            {
                "EnableAudio": True,
                "MasterVolume": 100,
                "MuteSoundInBackground": False,
                "ReduceSoundInBackground": False,
                "ReduceSoundInFastForward": False,
            }
        )
        cfg.setdefault("Emulation", {})["RunAheadFrames"] = 0
        cfg.setdefault("Snes", {}).update(
            {
                "RamPowerOnState": "AllZeros",
                "EnableRandomPowerOnState": False,
            }
        )
        (home_dir / "settings.json").write_text(json.dumps(cfg, indent=2) + "\n")
        if template and (template.parent / "Input.xml").is_file():
            shutil.copy2(template.parent / "Input.xml", home_dir / "Input.xml")

        shim_dir = REPO_ROOT / "Scripts"
        if str(shim_dir) not in sys.path:
            sys.path.insert(0, str(shim_dir))
        from Mesen2.mesen2_client_lib.bridge import MesenBridge  # noqa: E402

        with NativeSession(owner, "beta1-promo-capture", run_dir, deadline=600) as session:
            _pid, sock = session.launch_mesen(isolated_rom, home=home_dir)
            bridge = MesenBridge(str(sock), auto_reconnect=False, max_retries=0)
            driver = PromoDriver(bridge, socket_path=sock)
            # Align boot from slot 1 past attract/title into playable state
            driver.wait_until(
                lambda: driver.r8(Wram.MODULE) in (0x00, 0x01, 0x07, 0x09),
                "Boot reached title or file select",
                max_frames=900,
                step=10,
            )
            if driver.r8(Wram.MODULE) == 0x00:
                driver.tap("Start", hold_frames=4, settle_frames=20)
                driver.wait_until(
                    lambda: driver.r8(Wram.MODULE) in (0x01, 0x07, 0x09),
                    "File select after title",
                    max_frames=300,
                    step=6,
                )
            if driver.r8(Wram.MODULE) == 0x01:
                driver.tap("Start", hold_frames=4, settle_frames=20)
                driver.wait_until(
                    lambda: driver.r8(Wram.MODULE) in (0x07, 0x09) and driver.r8(Wram.SUBMODULE) == 0,
                    "Gameplay loaded from slot 1",
                    max_frames=1200,
                    step=10,
                )
            return callback(driver, self.out_dir)
