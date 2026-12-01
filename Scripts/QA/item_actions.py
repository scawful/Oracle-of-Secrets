#!/usr/bin/env python3
"""Roc's Cape, Gust Jar, and general boss-fight playtesting primitives.

Usable both from Python playtest drivers (e.g. D8 Twin Cloud Mantas showcase,
combat tests) and from `scene_director` JSON scenes.

All primitives operate on any session object exposing the `SceneSession` subset:
  - `session.r8(addr) -> int`
  - `session.read(addr, size) -> int`
  - `session.block(addr, length) -> bytes`
  - `session.advance(button="", frames=1) -> dict`
  - `session.last -> dict` (keys: x, y, dir, hp, module, submodule, room, frame)
  - `session.b.write_memory(addr, val)` / `session.b.read_block(addr, length, memtype)`

No emulator is needed to import or unit-test this module.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

try:
    from .video_pixel_inspector import (
        OAM_REGION_B_CURSOR_ADDR,
        analyze_oam_frame,
    )
except ImportError:  # pragma: no cover - direct sys.path import support
    from video_pixel_inspector import (  # type: ignore[no-redef]
        OAM_REGION_B_CURSOR_ADDR,
        analyze_oam_frame,
    )

# ---------------------------------------------------------------------------
# Oracle of Secrets WRAM / SRAM constants (grounded in Core/ & Items/)
# ---------------------------------------------------------------------------

# Link core state
LINK_Y = 0x7E0020
LINK_X = 0x7E0022
LINK_Z = 0x7E0024               # height above ground (0 or 0xFF = grounded)
LINK_Z_VEL = 0x7E0029
LINK_DIR = 0x7E002F             # 0=Up, 2=Down, 4=Left, 6=Right
LINK_JUMP_TIMER = 0x7E0046
LINK_JUMP_STATE = 0x7E004D
LINK_FALL_STATE = 0x7E005B      # 0=safe, >=1 falling into pit
LINK_STATE = 0x7E005D
LINK_IFRAMES = 0x7E031F
LINK_HP = 0x7EF36D
NMI_FRAME = 0x7E001A
GAME_MODULE = 0x7E0010
GAME_SUBMODULE = 0x7E0011
ROOM_ID = 0x7E00A0
CAM_X = 0x7E00E2
CAM_Y = 0x7E00E8

# Item equipping & dual-button bindings (Items/item_bindings.asm, Core/sram.asm)
MENU_SUB = 0x7E0200             # 4 = Items screen while module == 0x0E
EQUIPPED_Y = 0x7E0202
ITEM_BINDING_CURSOR = 0x7E02B3
ITEM_BINDING_LOGICAL = 0x7E02B4
ITEM_BINDING_ACTION = 0x7E02B5
ITEM_BINDING_BUTTON = 0x7E02B6
ITEM_BINDING_MENU_Y = 0x7E02B7  # Menu v5 active Y-bound item (restored to $0202 on close)
ITEM_BINDING_VERSION = 0x7EF3B9
ITEM_BINDING_SAVED_Y = 0x7EF3BA
ITEM_BINDING_SAVED_X = 0x7EF3BB

# Roc's Feather / Roc's Cape (Items/jump_feather.asm, Items/rocs_cape.asm, Core/symbols.asm)
ITEM_ROCS_CAPE = 0x11
ROCS_FEATHER_OWNED = 0x7EF34D   # 1=Feather, 2=Roc's Cape Lv2
FEATHER_FLIP_TIMER = 0x7FF3F6
FEATHER_FLIP_FRAME = 0x7FF3F7
FEATHER_FLIP_DIR = 0x7FF3F8
FEATHER_FLIP_ACTIVE = 0x7FF3F9
ROCS_CAPE_TIMER = 0x7FF3FA      # remaining glide frames
ROCS_CAPE_TICK = 0x7FF3FB       # elapsed glide frames (1-based)
ROCS_CAPE_STATE = 0x7FF3FC      # bit0=armed, bit1=gliding, bit2=used, bit3=dash/updraft, bit4=X
ROCS_CAPE_DIR = 0x7FF3FD
ROCS_CAPE_FRAME = 0x7FF3FE
ROCS_CAPE_UPDRAFT_TMR = 0x7FF3FF

# Gust Jar (Items/gust_jar.asm:31-44)
ITEM_GUST_JAR = 0x1D
GUST_JAR_OWNED = 0x7EF3AE
GUST_JAR_STATE = 0x7E0273       # 0=idle, 1=inhale, 2=blast wave
GUST_JAR_BUTTON = 0x7E0274      # 1=Y, 2=X
GUST_JAR_CHARGE = 0x7E0275      # 0..0x60 inhale frames
GUST_JAR_TIER = 0x7E0276        # 1, 2, or 3
GUST_JAR_DIR = 0x7E0277         # 0=U, 2=D, 4=L, 6=R
GUST_JAR_CAP_KIND = 0x7E0278    # 0=none, 1=sprite, 2=ancilla
GUST_JAR_CAP_SLOT = 0x7E0279
GUST_JAR_WAVE_TMR = 0x7E027A
GUST_JAR_WAVE_X = 0x7E027B      # u16
GUST_JAR_WAVE_Y = 0x7E027D      # u16
GUST_JAR_FLAGS = 0x7E027F       # bit0=wind_signal, bit1=launched_entity, bit2=pose_lock, bit3=recoil_peak

# Sprite tables ($7E0D00..$7E0E5F)
SPR_BASE = 0x7E0D00
SPR_LEN = 0x160

# Named item IDs matching Items/item_bindings.asm ItemBindings_Owner
ITEM_NAMES: dict[str, int] = {
    "bow": 0x01,
    "boomerang": 0x02,
    "hookshot": 0x03,
    "bombs": 0x04,
    "powder": 0x05,
    "bottle1": 0x06,
    "hammer": 0x07,
    "lamp": 0x08,
    "fire_rod": 0x09,
    "ice_rod": 0x0A,
    "mirror": 0x0B,
    "bottle2": 0x0C,
    "ocarina": 0x0D,
    "book": 0x0E,
    "somaria": 0x0F,
    "fishing_rod": 0x10,
    "rocs_feather": ITEM_ROCS_CAPE,
    "rocs_cape": ITEM_ROCS_CAPE,
    "feather": ITEM_ROCS_CAPE,
    "cape": ITEM_ROCS_CAPE,
    "bottle3": 0x12,
    "portal_rod": 0x19,
    "goldstar": 0x1A,
    "byrna": 0x1B,
    "bombchu": 0x1C,
    "gust_jar": ITEM_GUST_JAR,
    "gust": ITEM_GUST_JAR,
    "beetle": 0x1F,
    "clockwork_beetle": 0x1F,
    "switch_hook": 0x20,
    "lens": 0x21,
    "lens_of_truth": 0x21,
    "tempest_harp": 0x22,
}

DIR_TO_BUTTON = {"up": "Up", "down": "Down", "left": "Left", "right": "Right"}
DIR_TO_BYTE = {"up": 0, "down": 2, "left": 4, "right": 6}
BYTE_TO_DIR = {0: "up", 2: "down", 4: "left", 6: "right"}


class ActionFailed(RuntimeError):
    """Raised when an item action or boss playtest primitive fails a contract."""


class SafetyAbort(ActionFailed):
    """Raised by `wait_until_safe` on death, softlock, or pit fall."""

    def __init__(self, reason: str, message: str, *, state: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.state = state or {}


def _signed16(val: int) -> int:
    val &= 0xFFFF
    return val - 0x10000 if val & 0x8000 else val


def is_airborne(z: int) -> bool:
    """True while Link's $7E0024 Z-height is genuinely above the floor."""
    zv = int(z) & 0xFF
    return 0 < zv < 0xF0


def resolve_item_id(item: int | str) -> int:
    """Resolve an item name (`'rocs_cape'`, `'gust_jar'`) or int/hex ID to `1..0xFF`."""
    if isinstance(item, int) and not isinstance(item, bool):
        if 1 <= item <= 0xFF:
            return item
        raise ValueError(f"item id out of range 1..255: {item}")
    if isinstance(item, str):
        key = item.strip().lower().replace("-", "_").replace(" ", "_").replace("'", "")
        if key in ITEM_NAMES:
            return ITEM_NAMES[key]
        try:
            val = int(key, 0)
        except ValueError as exc:
            raise ValueError(f"unknown item name or id: {item!r}") from exc
        if 1 <= val <= 0xFF:
            return val
        raise ValueError(f"item id out of range 1..255: {item!r}")
    raise TypeError(f"unsupported item type: {type(item).__name__}")


def normalize_button_slot(button: str) -> str:
    b = str(button).strip().upper()
    if b not in ("Y", "X"):
        raise ValueError(f"item button slot must be 'Y' or 'X', got {button!r}")
    return b


def combine_buttons(*parts: str | Sequence[str] | None) -> str:
    """Combine button names / comma-separated lists into a deduplicated Mesen INPUT string."""
    order: list[str] = []
    seen: set[str] = set()
    for part in parts:
        if not part:
            continue
        tokens = [part] if isinstance(part, str) else list(part)
        for tok in tokens:
            if not tok:
                continue
            for raw in str(tok).replace("+", ",").split(","):
                btn = raw.strip()
                if not btn:
                    continue
                low = btn.lower()
                if low in DIR_TO_BUTTON:
                    btn = DIR_TO_BUTTON[low]
                elif len(btn) == 1 and btn.upper() in ("A", "B", "X", "Y", "L", "R"):
                    btn = btn.upper()
                if btn not in seen:
                    seen.add(btn)
                    order.append(btn)
    return ",".join(order)


def _write_u8(session: Any, addr: int, val: int) -> None:
    ok = session.b.write_memory(addr, int(val) & 0xFF)
    if not ok:
        raise ActionFailed(f"write_memory failed at 0x{addr:06X}")
    got = session.r8(addr)
    if got != (int(val) & 0xFF):
        raise ActionFailed(f"readback mismatch at 0x{addr:06X}: got {got:#04x}, wanted {val & 0xFF:#04x}")


def _link_center(session: Any) -> tuple[int, int]:
    last = getattr(session, "last", None)
    if isinstance(last, dict) and "x" in last and "y" in last:
        return int(last["x"]) + 8, int(last["y"]) + 12
    return session.read(LINK_X, 2) + 8, session.read(LINK_Y, 2) + 12


# ---------------------------------------------------------------------------
# Boss / Carrier tracking & directional aiming helpers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CarrierSpec:
    """Descriptor for a moving boss platform, carrier, or tracked sprite target."""

    name: str
    x_addr: int | None = None
    y_addr: int | None = None
    ride_addr: int | None = None
    ride_value: int | None = None
    y_offset: int = 0
    radius_x: int = 20
    radius_y: int = 16
    sprite_slot: int | None = None
    sprite_type: int | None = None


# Canonical D8 Twin Cloud Mantas carriers (Sprites/Bosses/d8_boss_ground.asm & phase_check.py)
D8_CARRIERS: dict[str, CarrierSpec] = {
    "mother": CarrierSpec(
        name="mother", x_addr=0x7ED408, y_addr=0x7ED40C,
        ride_addr=0x7ED489, ride_value=1, y_offset=0, radius_x=28, radius_y=20,
    ),
    "gale": CarrierSpec(
        name="gale", x_addr=0x7ED40A, y_addr=0x7ED40E,
        ride_addr=0x7ED489, ride_value=2, y_offset=0, radius_x=24, radius_y=18,
    ),
    "pad": CarrierSpec(
        name="pad", x_addr=0x7ED48C, y_addr=0x7ED48E,
        ride_addr=0x7ED489, ride_value=3, y_offset=-6, radius_x=18, radius_y=14,
    ),
}


def resolve_carrier(carrier: CarrierSpec | str | tuple[int, int] | dict[str, Any]) -> CarrierSpec | tuple[int, int]:
    if isinstance(carrier, CarrierSpec):
        return carrier
    if isinstance(carrier, str):
        key = carrier.strip().lower()
        if key in D8_CARRIERS:
            return D8_CARRIERS[key]
        raise ValueError(f"unknown carrier preset {carrier!r}; known: {sorted(D8_CARRIERS)}")
    if isinstance(carrier, (tuple, list)) and len(carrier) == 2:
        return (int(carrier[0]), int(carrier[1]))
    if isinstance(carrier, dict):
        if "x" in carrier and "y" in carrier and "x_addr" not in carrier:
            return (int(carrier["x"]), int(carrier["y"]))
        return CarrierSpec(
            name=str(carrier.get("name", "carrier")),
            x_addr=carrier.get("x_addr"),
            y_addr=carrier.get("y_addr"),
            ride_addr=carrier.get("ride_addr"),
            ride_value=carrier.get("ride_value"),
            y_offset=int(carrier.get("y_offset", 0)),
            radius_x=int(carrier.get("radius_x", 20)),
            radius_y=int(carrier.get("radius_y", 16)),
            sprite_slot=carrier.get("sprite_slot"),
            sprite_type=carrier.get("sprite_type"),
        )
    raise TypeError(f"unsupported carrier spec: {type(carrier).__name__}")


def read_carrier_pos(
    session: Any,
    carrier: CarrierSpec | str | tuple[int, int] | dict[str, Any] | Callable[[Any], tuple[int, int] | None],
) -> tuple[int, int] | None:
    """Read current world `(x, y)` of a carrier, boss sprite slot/type, or static target."""
    if callable(carrier):
        return carrier(session)
    spec = resolve_carrier(carrier)
    if isinstance(spec, tuple):
        return spec
    if spec.x_addr is not None and spec.y_addr is not None:
        return session.read(spec.x_addr, 2), (session.read(spec.y_addr, 2) + spec.y_offset) & 0xFFFF
    block = session.block(SPR_BASE, SPR_LEN)
    if spec.sprite_slot is not None:
        i = int(spec.sprite_slot)
        if 0 <= i < 16 and block[0xDD0 - 0xD00 + i] > 0:
            y = block[i] | (block[0x20 + i] << 8)
            x = block[0x10 + i] | (block[0x30 + i] << 8)
            return x + 8, (y + 8 + spec.y_offset) & 0xFFFF
        return None
    if spec.sprite_type is not None:
        lx, ly = _link_center(session)
        best: tuple[int, tuple[int, int]] | None = None
        for i in range(16):
            if block[0xDD0 - 0xD00 + i] >= 8 and block[0xE20 - 0xD00 + i] == spec.sprite_type:
                y = block[i] | (block[0x20 + i] << 8)
                x = block[0x10 + i] | (block[0x30 + i] << 8)
                dist = abs(_signed16(x + 8 - lx)) + abs(_signed16(y + 8 - ly))
                if best is None or dist < best[0]:
                    best = (dist, (x + 8, (y + 8 + spec.y_offset) & 0xFFFF))
        return best[1] if best is not None else None
    return None


def is_on_carrier(session: Any, carrier: CarrierSpec | str | dict[str, Any]) -> bool:
    """True when Link is currently standing/riding on `carrier`."""
    spec = resolve_carrier(carrier)
    if isinstance(spec, tuple):
        lx, ly = _link_center(session)
        return abs(_signed16(spec[0] - lx)) <= 16 and abs(_signed16(spec[1] - ly)) <= 16 and not is_airborne(session.r8(LINK_Z))
    if spec.ride_addr is not None and spec.ride_value is not None:
        return session.r8(spec.ride_addr) == spec.ride_value and not is_airborne(session.r8(LINK_Z))
    pos = read_carrier_pos(session, spec)
    if pos is None:
        return False
    lx, ly = _link_center(session)
    return (
        abs(_signed16(pos[0] - lx)) <= spec.radius_x
        and abs(_signed16(pos[1] - ly)) <= spec.radius_y
        and not is_airborne(session.r8(LINK_Z))
    )


def steer_toward(
    lx: int,
    ly: int,
    tx: int,
    ty: int,
    *,
    deadzone: int = 4,
    diagonal_slack: int = 8,
) -> list[str]:
    """Return D-pad buttons moving `(lx, ly)` toward `(tx, ty)` (16-bit wrap-safe)."""
    dx = _signed16(tx - lx)
    dy = _signed16(ty - ly)
    if abs(dx) <= deadzone and abs(dy) <= deadzone:
        return []
    buttons: list[str] = []
    if abs(dx) >= abs(dy):
        if abs(dx) > deadzone:
            buttons.append("Right" if dx > 0 else "Left")
        if abs(dy) > max(deadzone, diagonal_slack):
            buttons.append("Down" if dy > 0 else "Up")
    else:
        if abs(dy) > deadzone:
            buttons.append("Down" if dy > 0 else "Up")
        if abs(dx) > max(deadzone, diagonal_slack):
            buttons.append("Right" if dx > 0 else "Left")
    return buttons


def cardinal_toward(lx: int, ly: int, tx: int, ty: int) -> tuple[str, int, int]:
    """Return `(dir_name, dx, dy)` for cardinal facing from `(lx, ly)` to `(tx, ty)`."""
    dx = _signed16(tx - lx)
    dy = _signed16(ty - ly)
    if abs(dx) >= abs(dy):
        return ("right" if dx >= 0 else "left"), dx, dy
    return ("down" if dy >= 0 else "up"), dx, dy


def face_toward(
    session: Any,
    target: CarrierSpec | str | tuple[int, int] | dict[str, Any] | Callable[[Any], tuple[int, int] | None],
    *,
    method: str = "input",
    verify: bool = False,
) -> dict[str, Any]:
    """Face Link toward a world coordinate, carrier, or sprite target."""
    if isinstance(target, str) and target.strip().lower() in DIR_TO_BUTTON:
        direction = target.strip().lower()
        dx, dy = 0, 0
    else:
        pos = read_carrier_pos(session, target)
        if pos is None:
            raise ActionFailed(f"face_toward: target {target!r} not currently active")
        lx, ly = _link_center(session)
        direction, dx, dy = cardinal_toward(lx, ly, pos[0], pos[1])

    want_byte = DIR_TO_BYTE[direction]
    if method == "poke":
        _write_u8(session, LINK_DIR, want_byte)
    else:
        if session.r8(LINK_DIR) != want_byte:
            session.advance(DIR_TO_BUTTON[direction], 1)
            session.advance("", 1)
    actual = session.r8(LINK_DIR)
    if verify and actual != want_byte:
        raise ActionFailed(f"face_toward: $2F DIR={actual}, wanted {want_byte} ({direction})")
    return {"dir": direction, "dir_byte": actual, "wanted_byte": want_byte, "dx": dx, "dy": dy, "ok": actual == want_byte}


# ---------------------------------------------------------------------------
# Safe wait_until + OAM hole / overflow monitor
# ---------------------------------------------------------------------------

def wait_until_safe(
    session: Any,
    predicate: Callable[[Any], Any],
    max_frames: int,
    *,
    button: str = "",
    chunk: int = 1,
    abort_on_death: bool = True,
    abort_on_softlock_frames: int = 0,
    abort_on_pit: bool = False,
    on_tick: Callable[[Any, int], None] | None = None,
    label: str = "wait_until_safe",
) -> dict[str, Any]:
    """Advance frames until `predicate(session)` is truthy, aborting on death/softlock/pit."""
    spent = 0
    prev_nmi = session.r8(NMI_FRAME)
    frozen_nmi_frames = 0
    step_chunk = max(1, min(4, int(chunk)))
    if on_tick is not None or abort_on_softlock_frames > 0:
        step_chunk = 1

    while spent < max_frames:
        if predicate(session):
            return {"matched": True, "frames": spent, "label": label}

        n = min(step_chunk, max_frames - spent)
        s = session.advance(button, n)
        adv = getattr(session, "last_advance", n) or n
        spent += adv

        if on_tick is not None:
            on_tick(session, spent)

        if abort_on_death:
            mod = s.get("module", session.r8(GAME_MODULE)) if isinstance(s, dict) else session.r8(GAME_MODULE)
            hp = s.get("hp", session.r8(LINK_HP)) if isinstance(s, dict) else session.r8(LINK_HP)
            if mod == 0x12 or hp == 0:
                raise SafetyAbort(
                    "death",
                    f"{label}: Link died at frame +{spent} (module={mod:#04x}, hp={hp})",
                    state={"frames": spent, "module": mod, "hp": hp},
                )

        if abort_on_pit:
            pit = session.r8(LINK_FALL_STATE)
            if pit != 0:
                raise SafetyAbort(
                    "pit",
                    f"{label}: Link fell into pit at frame +{spent} ($5B={pit:#04x})",
                    state={"frames": spent, "pit": pit},
                )

        if abort_on_softlock_frames > 0:
            nmi = session.r8(NMI_FRAME)
            if nmi == prev_nmi:
                frozen_nmi_frames += adv
                if frozen_nmi_frames >= abort_on_softlock_frames:
                    raise SafetyAbort(
                        "softlock",
                        f"{label}: NMI $7E001A frozen at {nmi:#04x} for {frozen_nmi_frames} frames",
                        state={"frames": spent, "nmi": nmi, "frozen_nmi_frames": frozen_nmi_frames},
                    )
            else:
                prev_nmi = nmi
                frozen_nmi_frames = 0

    if predicate(session):
        return {"matched": True, "frames": spent, "label": label}
    return {"matched": False, "frames": spent, "label": label}


class OamMonitor:
    """Lightweight per-still / per-tick OAM hole & overflow monitor (no screenshots needed)."""

    def __init__(self, *, every: int = 1, fail_on_error: bool = False) -> None:
        self.every = max(1, int(every))
        self.fail_on_error = bool(fail_on_error)
        self.samples = 0
        self.max_visible = 0
        self.max_scanline_sprites = 0
        self.max_scanline_slivers = 0
        self.issues: list[dict[str, Any]] = []
        self._tick = 0
        self._prev_room: int | None = None
        self._prev_module: int | None = None
        self._prev_bgset1: int | None = None
        self._prev_maingfx: int | None = None

    def check_oam(
        self,
        raw_oam: bytes | bytearray,
        *,
        label: str = "",
        emu_frame: int | None = None,
        room: int | None = None,
        module: int | None = None,
        link_screen_xy: tuple[int, int] | None = None,
        link_iframes: int = 0,
        maingfx: int | None = None,
        bgset1: int | None = None,
        oam_region_b_cursor: int | None = None,
        oam_region_c_cursor: int | None = None,
        oam_ext: bytes | bytearray | None = None,
    ) -> dict[str, Any]:
        same_room = (
            self._prev_room is not None
            and room is not None
            and room == self._prev_room
            and module == self._prev_module
        )
        info = analyze_oam_frame(
            raw_oam,
            oam_ext=oam_ext,
            link_screen_xy=link_screen_xy,
            link_iframes=link_iframes,
            bgset1=bgset1,
            prev_bgset1=self._prev_bgset1,
            maingfx=maingfx,
            prev_maingfx=self._prev_maingfx,
            oam_region_b_cursor=oam_region_b_cursor,
            oam_region_c_cursor=oam_region_c_cursor,
            same_room=same_room,
        )
        self.samples += 1
        self.max_visible = max(self.max_visible, info["visible_count"])
        self.max_scanline_sprites = max(self.max_scanline_sprites, info["scanline_max_sprites"])
        self.max_scanline_slivers = max(self.max_scanline_slivers, info["scanline_max_slivers"])

        if room is not None:
            self._prev_room = room
        if module is not None:
            self._prev_module = module
        if bgset1 is not None:
            self._prev_bgset1 = bgset1
        if maingfx is not None:
            self._prev_maingfx = maingfx

        frame_issues: list[dict[str, Any]] = []
        for risk in info["hole_risks"]:
            frame_issues.append({"kind": "oam_hole", "label": label, "emu_frame": emu_frame, **risk})
        if info["count_overflow"]:
            frame_issues.append({"kind": "oam_count_overflow", "label": label, "emu_frame": emu_frame,
                                 "visible": info["visible_count"]})
        if info["overflow_0aa1"]:
            frame_issues.append({"kind": "oam_overflow_0aa1", "label": label, "emu_frame": emu_frame,
                                 "reason": info["overflow_0aa1_reason"]})
        for reason in info.get("region_overflow_reasons") or ():
            frame_issues.append({"kind": "oam_region_overflow", "label": label, "emu_frame": emu_frame,
                                 "reason": reason})
        if info["range_over_scanlines"]:
            worst = max(info["range_over_scanlines"], key=lambda r: r["sprites"])
            frame_issues.append({"kind": "oam_range_over", "label": label, "emu_frame": emu_frame, **worst})
        if info["time_over_scanlines"]:
            worst = max(info["time_over_scanlines"], key=lambda r: r["slivers"])
            frame_issues.append({"kind": "oam_time_over", "label": label, "emu_frame": emu_frame, **worst})

        self.issues.extend(frame_issues)
        if frame_issues and self.fail_on_error:
            raise ActionFailed(f"OAM monitor error at {label or emu_frame}: {frame_issues[0]}")
        return {
            "visible_count": info["visible_count"],
            "scanline_max_sprites": info["scanline_max_sprites"],
            "scanline_max_slivers": info["scanline_max_slivers"],
            "issues": frame_issues,
        }

    def sample_session(self, session: Any, *, label: str = "", force: bool = False) -> dict[str, Any] | None:
        self._tick += 1
        if not force and self._tick > 1 and (self._tick - 1) % self.every != 0:
            return None
        oam = session.b.read_block(0, 544, "SnesSpriteRam")
        if not oam:
            return None
        low = session.block(0x7E0000, 0x100)
        word = lambda o: low[o] | (low[o + 1] << 8)  # noqa: E731
        gfx_hdr = session.block(0x7E0AA0, 2)
        cursors = session.block(OAM_REGION_B_CURSOR_ADDR, 4)
        lx = _signed16(word(0x22) - word(0xE2))
        ly = _signed16(word(0x20) - word(0xE8))
        return self.check_oam(
            bytes(oam),
            label=label or getattr(session, "phase", ""),
            emu_frame=getattr(session, "frame_count", None),
            room=word(0xA0),
            module=low[0x10],
            link_screen_xy=(lx, ly),
            link_iframes=session.r8(LINK_IFRAMES),
            maingfx=gfx_hdr[0],
            bgset1=gfx_hdr[1],
            oam_region_b_cursor=cursors[0] | (cursors[1] << 8),
            oam_region_c_cursor=cursors[2] | (cursors[3] << 8),
        )

    def report(self) -> dict[str, Any]:
        return {
            "passed": len(self.issues) == 0,
            "samples": self.samples,
            "max_visible_oam": self.max_visible,
            "max_scanline_sprites": self.max_scanline_sprites,
            "max_scanline_slivers": self.max_scanline_slivers,
            "issue_count": len(self.issues),
            "issues": self.issues[:64],
        }


# ---------------------------------------------------------------------------
# Item equip primitive (Y & X dual-button support)
# ---------------------------------------------------------------------------

def equip_item(
    session: Any,
    item: int | str,
    *,
    button: str = "Y",
    method: str = "auto",
    max_steps: int = 28,
) -> dict[str, Any]:
    """Equip `item` (name or ID) onto `button` (`'Y'` or `'X'`).

    `method`:
      - `'menu'`: drives the Items pause menu via controller (`Start`, `Right`
        until `$0202 == item`, optional `X` to bind X slot, `Start` to close).
      - `'poke'`: directly writes `$0202/$7EF3BA` (Y) or `$7EF3B9/$7EF3BB` (X)
        without pause-menu frames (ideal inside boss showcase captures).
      - `'auto'`: uses `'menu'` for Y and `'menu'` for X when in playable mode,
        returning immediately if already bound.
    """
    item_id = resolve_item_id(item)
    slot = normalize_button_slot(button)
    prev_y = session.r8(EQUIPPED_Y)
    prev_x = session.r8(ITEM_BINDING_SAVED_X)
    prev = prev_y if slot == "Y" else prev_x

    if slot == "Y" and prev_y == item_id:
        return {"item": item_id, "button": slot, "previous": prev, "equipped": item_id, "method": "already_equipped"}
    if slot == "X" and prev_x == item_id and session.r8(ITEM_BINDING_VERSION) == 1:
        return {"item": item_id, "button": slot, "previous": prev, "equipped": item_id, "method": "already_equipped"}

    chosen = method.strip().lower()
    if chosen not in ("auto", "menu", "poke"):
        raise ValueError(f"equip_item method must be auto|menu|poke, got {method!r}")

    if chosen == "poke":
        _write_u8(session, ITEM_BINDING_VERSION, 1)
        if slot == "Y":
            _write_u8(session, EQUIPPED_Y, item_id)
            _write_u8(session, ITEM_BINDING_MENU_Y, item_id)
            _write_u8(session, ITEM_BINDING_SAVED_Y, item_id)
            _write_u8(session, ITEM_BINDING_CURSOR, item_id)
        else:
            _write_u8(session, ITEM_BINDING_SAVED_X, item_id)
        return {"item": item_id, "button": slot, "previous": prev, "equipped": item_id, "method": "poke"}

    # Controller-driven Menu v5 equip (Menu/menu_item_bindings.asm):
    # Right moves cursor $0202; Y binds $0202 -> ItemBindingMenuY ($7E02B7);
    # X assigns ItemBindingSavedX ($7EF3BB); Start close writes $7E02B7 -> $0202.
    def _tap_menu(btn: str) -> None:
        session.advance(btn, 2)
        for _ in range(6):
            session.advance("", 1)

    _tap_menu("Start")
    res_open = wait_until_safe(
        session,
        lambda s: s.r8(GAME_MODULE) == 0x0E and s.r8(MENU_SUB) == 4,
        240,
        abort_on_death=False,
        label="equip open Items screen",
    )
    if not res_open["matched"]:
        raise ActionFailed(f"equip_item({item_id:#04x}, {slot}): Items screen did not open")

    for _ in range(max_steps):
        if session.r8(EQUIPPED_Y) == item_id:
            break
        _tap_menu("Right")
    else:
        raise ActionFailed(f"equip_item({item_id:#04x}, {slot}): item not reachable on Items screen")

    if slot == "Y":
        # Press Y to latch ItemBindingMenuY ($7E02B7) so Menu_Bindings_Close keeps it
        _tap_menu("Y")
        if session.r8(ITEM_BINDING_MENU_Y) != item_id:
            _tap_menu("Y")
        if session.r8(ITEM_BINDING_MENU_Y) != item_id:
            raise ActionFailed(
                f"equip_item({item_id:#04x}, Y): ItemBindingMenuY={session.r8(ITEM_BINDING_MENU_Y):#04x}"
            )
    else:
        # Pressing X on the highlighted item assigns ItemBindingSavedX ($7EF3BB)
        _tap_menu("X")
        if session.r8(ITEM_BINDING_SAVED_X) != item_id:
            # If it was already equal and toggled off, press X once more
            _tap_menu("X")
        if session.r8(ITEM_BINDING_SAVED_X) != item_id:
            raise ActionFailed(
                f"equip_item({item_id:#04x}, X): ItemBindingSavedX={session.r8(ITEM_BINDING_SAVED_X):#04x}"
            )

    _tap_menu("Start")
    res_close = wait_until_safe(
        session,
        lambda s: s.r8(GAME_MODULE) in (7, 9) and s.r8(GAME_SUBMODULE) == 0,
        240,
        abort_on_death=False,
        label="equip close Items screen",
    )
    if not res_close["matched"]:
        raise ActionFailed(f"equip_item({item_id:#04x}, {slot}): did not return to gameplay")
    actual = session.r8(EQUIPPED_Y) if slot == "Y" else session.r8(ITEM_BINDING_SAVED_X)
    if actual != item_id:
        raise ActionFailed(
            f"equip_item({item_id:#04x}, {slot}): post-close equipped={actual:#04x}, wanted {item_id:#04x}"
        )
    return {"item": item_id, "button": slot, "previous": prev, "equipped": actual, "method": "menu"}


# ---------------------------------------------------------------------------
# Roc's Cape primitives: jump & glide
# ---------------------------------------------------------------------------

def read_rocs_cape_state(session: Any) -> dict[str, int | bool]:
    """Read live Roc's Cape & jump WRAM telemetry."""
    low = session.block(0x7E0020, 0x40)  # $20..$5F
    cape = session.block(FEATHER_FLIP_TIMER, 10)  # $7FF3F6..$7FF3FF
    z = low[0x24 - 0x20]
    state = cape[ROCS_CAPE_STATE - FEATHER_FLIP_TIMER]
    return {
        "x": low[0x22 - 0x20] | (low[0x23 - 0x20] << 8),
        "y": low[0x20 - 0x20] | (low[0x21 - 0x20] << 8),
        "z": z,
        "airborne": is_airborne(z),
        "z_vel": low[0x29 - 0x20],
        "dir": low[0x2F - 0x20],
        "jump_timer": low[0x46 - 0x20],
        "jump_state": low[0x4D - 0x20],
        "pit": low[0x5B - 0x20],
        "link_state": low[0x5D - 0x20],
        "flip_timer": cape[0],
        "flip_frame": cape[1],
        "flip_active": bool(cape[3]),
        "cape_timer": cape[4],
        "cape_tick": cape[5],
        "cape_state": state,
        "cape_armed": bool(state & 0x01),
        "cape_gliding": bool(state & 0x02),
        "cape_boosted": bool(state & 0x08),
        "cape_frame": cape[8],
        "updraft_tmr": cape[9],
    }


def _resolve_steer(
    steer: Any,
    session: Any,
    frame_idx: int,
    cape_state: dict[str, Any],
    default_dir: str | Sequence[str] | None,
    carrier: Any,
) -> str | Sequence[str] | None:
    if carrier is not None:
        pos = read_carrier_pos(session, carrier)
        if pos is not None:
            lx, ly = _link_center(session)
            btns = steer_toward(lx, ly, pos[0], pos[1], deadzone=3, diagonal_slack=6)
            if btns:
                return btns
    if steer is None:
        return default_dir
    if callable(steer):
        return steer(session, frame_idx, cape_state)
    if isinstance(steer, str):
        return steer
    if isinstance(steer, (list, tuple)) and steer:
        # Schedule: [(frame_offset, direction), ...] or [{"frame": N, "dir": "right"}, ...]
        first = steer[0]
        if isinstance(first, (tuple, list)) and len(first) == 2 and isinstance(first[0], int):
            chosen = default_dir
            for f_off, d in steer:
                if frame_idx >= int(f_off):
                    chosen = d
            return chosen
        if isinstance(first, dict) and "frame" in first:
            chosen = default_dir
            for item in steer:
                if frame_idx >= int(item["frame"]):
                    chosen = item.get("dir", item.get("button"))
            return chosen
        return steer  # plain list of button strings
    return default_dir


def rocs_cape_jump(
    session: Any,
    *,
    button: str = "X",
    direction: str | Sequence[str] | None = None,
    hold_frames: int = 6,
    wait_landing: bool = True,
    max_air_frames: int = 90,
    pit_safe: bool = True,
    require_safe_landing: bool = False,
    carrier: Any = None,
    auto_equip: bool = False,
    equip_method: str = "auto",
    oam_monitor: OamMonitor | None = None,
    on_tick: Callable[[Any, int, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Perform a Roc's Feather / Roc's Cape short jump, tracking Z-height and pit-safe landing."""
    slot = normalize_button_slot(button)
    if auto_equip:
        equip_item(session, ITEM_ROCS_CAPE, button=slot, method=equip_method)

    start_snap = read_rocs_cape_state(session)
    start_pos = (start_snap["x"], start_snap["y"])
    max_z = int(start_snap["z"]) if start_snap["airborne"] else 0
    airborne_seen = bool(start_snap["airborne"])
    airborne_frames = 0
    flip_frames = 0
    glide_frames = 0
    pit_fallen = False
    landed = False
    carrier_landed = False
    frames = 0

    total_budget = max(hold_frames, max_air_frames) if wait_landing else hold_frames

    for idx in range(total_budget):
        cur_dir = _resolve_steer(None, session, idx, start_snap, direction, carrier)
        btns = combine_buttons(slot if idx < hold_frames else None, cur_dir)
        session.advance(btns, 1)
        frames += 1

        st = read_rocs_cape_state(session)
        if oam_monitor is not None:
            oam_monitor.sample_session(session, label="rocs_cape_jump")
        if on_tick is not None:
            on_tick(session, frames, st)

        if st["airborne"]:
            airborne_seen = True
            airborne_frames += 1
            if int(st["z"]) > max_z:
                max_z = int(st["z"])
        if st["flip_active"]:
            flip_frames += 1
        if st["cape_gliding"]:
            glide_frames += 1

        if int(st["pit"]) != 0:
            pit_fallen = True
            if pit_safe:
                break

        if carrier is not None and idx >= hold_frames and is_on_carrier(session, carrier):
            carrier_landed = True
            landed = True
            break

        if wait_landing and idx >= hold_frames and airborne_seen and not st["airborne"] and int(st["jump_timer"]) == 0:
            landed = True
            break

    end_snap = read_rocs_cape_state(session)
    result = {
        "action": "rocs_cape_jump",
        "button": slot,
        "start_pos": list(start_pos),
        "end_pos": [end_snap["x"], end_snap["y"]],
        "frames": frames,
        "airborne_seen": airborne_seen,
        "airborne_frames": airborne_frames,
        "max_z": max_z,
        "flip_frames": flip_frames,
        "glide_frames": glide_frames,
        "landed": landed,
        "carrier_landed": carrier_landed,
        "pit_fallen": pit_fallen,
        "pit_safe_ok": not pit_fallen,
    }
    if require_safe_landing and (pit_fallen or not landed):
        raise ActionFailed(f"rocs_cape_jump failed safe landing: {result}")
    return result


def rocs_cape_glide(
    session: Any,
    *,
    button: str = "X",
    direction: str | Sequence[str] | None = None,
    glide_frames: int = 34,
    steer: Any = None,
    carrier: Any = None,
    wait_landing: bool = True,
    max_frames: int = 140,
    pit_safe: bool = True,
    require_safe_landing: bool = False,
    require_glide: bool = False,
    auto_equip: bool = False,
    equip_method: str = "auto",
    oam_monitor: OamMonitor | None = None,
    on_tick: Callable[[Any, int, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Jump and hold X/Y past apex to engage Roc's Cape glide, with steering & carrier landing."""
    slot = normalize_button_slot(button)
    if auto_equip:
        equip_item(session, ITEM_ROCS_CAPE, button=slot, method=equip_method)

    start_snap = read_rocs_cape_state(session)
    start_pos = (start_snap["x"], start_snap["y"])
    max_z = int(start_snap["z"]) if start_snap["airborne"] else 0
    airborne_seen = bool(start_snap["airborne"])
    armed_seen = bool(start_snap["cape_armed"])
    glide_engaged = bool(start_snap["cape_gliding"])
    updraft_boost_seen = bool(start_snap["cape_boosted"])
    airborne_frames = 0
    actual_glide_frames = 0
    pit_fallen = False
    landed = False
    carrier_landed = False
    frames = 0
    holding_button = True
    last_st = start_snap

    for idx in range(max_frames):
        cur_dir = _resolve_steer(steer, session, idx, last_st, direction, carrier)
        btns = combine_buttons(slot if holding_button else None, cur_dir)
        session.advance(btns, 1)
        frames += 1

        st = read_rocs_cape_state(session)
        last_st = st
        if oam_monitor is not None:
            oam_monitor.sample_session(session, label="rocs_cape_glide")
        if on_tick is not None:
            on_tick(session, frames, st)

        if st["airborne"]:
            airborne_seen = True
            airborne_frames += 1
            if int(st["z"]) > max_z:
                max_z = int(st["z"])
        if st["cape_armed"]:
            armed_seen = True
        if st["cape_gliding"]:
            glide_engaged = True
            actual_glide_frames += 1
        if st["cape_boosted"]:
            updraft_boost_seen = True

        if int(st["pit"]) != 0:
            pit_fallen = True
            if pit_safe:
                break

        # Release button once desired glide frames have elapsed (or fallback takeoff+glide budget)
        if holding_button:
            if actual_glide_frames >= glide_frames:
                holding_button = False
            elif not glide_engaged and frames >= glide_frames + 24:
                holding_button = False

        if carrier is not None and frames >= 8 and is_on_carrier(session, carrier):
            carrier_landed = True
            landed = True
            holding_button = False
            break

        if not holding_button and not wait_landing:
            break

        if wait_landing and airborne_seen and not st["airborne"] and not st["cape_gliding"] and frames >= 8:
            landed = True
            break

    end_snap = read_rocs_cape_state(session)
    result = {
        "action": "rocs_cape_glide",
        "button": slot,
        "start_pos": list(start_pos),
        "end_pos": [end_snap["x"], end_snap["y"]],
        "frames": frames,
        "airborne_seen": airborne_seen,
        "airborne_frames": airborne_frames,
        "max_z": max_z,
        "armed_seen": armed_seen,
        "glide_engaged": glide_engaged,
        "glide_frames": actual_glide_frames,
        "updraft_boost_seen": updraft_boost_seen,
        "landed": landed,
        "carrier_landed": carrier_landed,
        "pit_fallen": pit_fallen,
        "pit_safe_ok": not pit_fallen,
    }
    if require_glide and not glide_engaged:
        raise ActionFailed(f"rocs_cape_glide never entered glide state ($7FF3FC bit1): {result}")
    if require_safe_landing and (pit_fallen or not landed):
        raise ActionFailed(f"rocs_cape_glide failed safe landing: {result}")
    return result


def jump_to_carrier(
    session: Any,
    carrier: CarrierSpec | str | dict[str, Any],
    *,
    button: str = "X",
    use_glide: bool = True,
    glide_frames: int = 36,
    max_frames: int = 120,
    pit_safe: bool = True,
    require_safe_landing: bool = False,
    auto_equip: bool = False,
    oam_monitor: OamMonitor | None = None,
    on_tick: Callable[[Any, int, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Face a moving boss carrier (e.g. Mother/Gale/Pad) and Roc's Cape jump/glide onto it."""
    pos = read_carrier_pos(session, carrier)
    if pos is None:
        raise ActionFailed(f"jump_to_carrier: carrier {carrier!r} not active")
    lx, ly = _link_center(session)
    direction, _, _ = cardinal_toward(lx, ly, pos[0], pos[1])
    if use_glide:
        return rocs_cape_glide(
            session,
            button=button,
            direction=direction,
            glide_frames=glide_frames,
            carrier=carrier,
            wait_landing=True,
            max_frames=max_frames,
            pit_safe=pit_safe,
            require_safe_landing=require_safe_landing,
            auto_equip=auto_equip,
            oam_monitor=oam_monitor,
            on_tick=on_tick,
        )
    return rocs_cape_jump(
        session,
        button=button,
        direction=direction,
        hold_frames=6,
        wait_landing=True,
        max_air_frames=max_frames,
        pit_safe=pit_safe,
        require_safe_landing=require_safe_landing,
        carrier=carrier,
        auto_equip=auto_equip,
        oam_monitor=oam_monitor,
        on_tick=on_tick,
    )


# ---------------------------------------------------------------------------
# Gust Jar primitives: suck (inhale/capture) & fire (blast/launch)
# ---------------------------------------------------------------------------

def read_gust_jar_state(session: Any) -> dict[str, int | bool]:
    """Read live Gust Jar volatile WRAM block ($7E0273..$7E027F)."""
    buf = session.block(GUST_JAR_STATE, 13)
    flags = buf[12]
    return {
        "state": buf[0],
        "button": buf[1],
        "charge": buf[2],
        "tier": buf[3],
        "dir": buf[4],
        "cap_kind": buf[5],
        "cap_slot": buf[6],
        "wave_tmr": buf[7],
        "wave_x": buf[8] | (buf[9] << 8),
        "wave_y": buf[10] | (buf[11] << 8),
        "flags": flags,
        "wind_signal": bool(flags & 0x01),
        "launched_entity": bool(flags & 0x02),
        "pose_locked": bool(flags & 0x04),
        "recoil_peak": bool(flags & 0x08),
    }


def gust_jar_suck(
    session: Any,
    *,
    button: str = "Y",
    direction: str | None = None,
    target: Any = None,
    max_frames: int = 90,
    min_frames: int = 8,
    target_tier: int | None = None,
    stop_on_capture: bool = True,
    puff_watch_addr: int | None = None,
    release_after: bool = False,
    auto_equip: bool = False,
    equip_method: str = "auto",
    face_method: str = "input",
    oam_monitor: OamMonitor | None = None,
    on_tick: Callable[[Any, int, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Equip Gust Jar ($1D), face target/direction, and hold vacuum until capture/puff/tier."""
    slot = normalize_button_slot(button)
    if auto_equip:
        equip_item(session, ITEM_GUST_JAR, button=slot, method=equip_method)

    if direction is not None:
        face_toward(session, direction, method=face_method)
    elif target is not None:
        face_toward(session, target, method=face_method)

    puff_before = session.r8(puff_watch_addr) if puff_watch_addr is not None else None
    puff_stripped = False
    inhale_seen = False
    inhale_frames = 0
    max_charge = 0
    max_tier = 0
    captured = False
    cap_kind = 0
    cap_slot = 0
    wind_signal_seen = False
    frames = 0
    stop_reason = "max_frames"

    for _ in range(max_frames):
        session.advance(slot, 1)
        frames += 1

        st = read_gust_jar_state(session)
        if oam_monitor is not None:
            oam_monitor.sample_session(session, label="gust_jar_suck")
        if on_tick is not None:
            on_tick(session, frames, st)

        if st["state"] == 1:
            inhale_seen = True
            inhale_frames += 1
        if int(st["charge"]) > max_charge:
            max_charge = int(st["charge"])
        if int(st["tier"]) > max_tier:
            max_tier = int(st["tier"])
        if st["wind_signal"]:
            wind_signal_seen = True
        if int(st["cap_kind"]) != 0:
            captured = True
            cap_kind = int(st["cap_kind"])
            cap_slot = int(st["cap_slot"])

        if puff_watch_addr is not None and puff_before is not None:
            cur_puff = session.r8(puff_watch_addr)
            if cur_puff != puff_before and bin(cur_puff).count("1") < bin(puff_before).count("1"):
                puff_stripped = True
                if frames >= min_frames:
                    stop_reason = "puff_stripped"
                    break

        if stop_on_capture and captured and frames >= min_frames:
            stop_reason = "captured"
            break

        if target_tier is not None and max_tier >= int(target_tier) and frames >= min_frames:
            stop_reason = f"tier_{target_tier}"
            break

    puff_after = session.r8(puff_watch_addr) if puff_watch_addr is not None else None
    result: dict[str, Any] = {
        "action": "gust_jar_suck",
        "button": slot,
        "frames": frames,
        "inhale_seen": inhale_seen,
        "inhale_frames": inhale_frames,
        "max_charge": max_charge,
        "max_tier": max_tier,
        "captured": captured,
        "cap_kind": cap_kind,
        "cap_slot": cap_slot,
        "wind_signal_seen": wind_signal_seen,
        "puff_before": puff_before,
        "puff_after": puff_after,
        "puff_stripped": puff_stripped,
        "stop_reason": stop_reason,
    }
    if release_after:
        result["fire"] = gust_jar_fire(
            session,
            button=slot,
            wait_wave_end=True,
            oam_monitor=oam_monitor,
            on_tick=on_tick,
        )
    return result


def gust_jar_fire(
    session: Any,
    *,
    button: str = "Y",
    direction: str | None = None,
    target: Any = None,
    tap_frames: int = 6,
    wait_wave_end: bool = True,
    max_frames: int = 45,
    face_method: str = "input",
    oam_monitor: OamMonitor | None = None,
    on_tick: Callable[[Any, int, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Release Gust Jar vacuum to fire blast wave / launch captured entity."""
    slot = normalize_button_slot(button)
    st0 = read_gust_jar_state(session)
    was_inhaling = st0["state"] == 1
    had_capture = int(st0["cap_kind"]) != 0

    if not was_inhaling:
        if direction is not None:
            face_toward(session, direction, method=face_method)
        elif target is not None:
            face_toward(session, target, method=face_method)
        for _ in range(max(1, int(tap_frames))):
            session.advance(slot, 1)
    elif direction is not None or target is not None:
        # Optional aim nudge before release (poke or 1-frame hold with slot kept pressed)
        if face_method == "poke":
            face_toward(session, direction if direction is not None else target, method="poke")
        else:
            aim_dir = direction
            if aim_dir is None and target is not None:
                pos = read_carrier_pos(session, target)
                if pos is not None:
                    lx, ly = _link_center(session)
                    aim_dir, _, _ = cardinal_toward(lx, ly, pos[0], pos[1])
            if aim_dir is not None:
                session.advance(combine_buttons(slot, aim_dir), 1)

    blast_seen = False
    launched_entity = False
    peak_wave_tmr = 0
    wave_frames = 0
    wave_positions: list[list[int]] = []
    frames = 0

    for _ in range(max_frames):
        session.advance("", 1)
        frames += 1

        st = read_gust_jar_state(session)
        if oam_monitor is not None:
            oam_monitor.sample_session(session, label="gust_jar_fire")
        if on_tick is not None:
            on_tick(session, frames, st)

        if st["state"] == 2 or int(st["wave_tmr"]) > 0:
            blast_seen = True
            wave_frames += 1
            if int(st["wave_tmr"]) > peak_wave_tmr:
                peak_wave_tmr = int(st["wave_tmr"])
            wave_positions.append([int(st["wave_x"]), int(st["wave_y"])])
        if st["launched_entity"]:
            launched_entity = True

        if blast_seen and not wait_wave_end:
            break
        if wait_wave_end and blast_seen and st["state"] == 0 and int(st["wave_tmr"]) == 0:
            break

    return {
        "action": "gust_jar_fire",
        "button": slot,
        "was_inhaling": was_inhaling,
        "had_capture": had_capture,
        "frames": frames,
        "blast_seen": blast_seen,
        "launched_entity": launched_entity,
        "peak_wave_tmr": peak_wave_tmr,
        "wave_frames": wave_frames,
        "wave_positions": wave_positions[:32],
    }
