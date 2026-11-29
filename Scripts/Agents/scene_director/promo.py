"""Promo layer for scene takes: framing, safety, enemy-aware movement. Offline logic only.

The runner reads RAM and feeds these helpers; nothing here talks to Mesen, so the
decisions are unit-tested without an emulator (Tests/test_scene_director.py).

Framing: Link's screen position is $22/$20 minus the camera $E2/$E8. A take counts
frames where Link's 16x24 body leaves the scene's safe area (the part of the
256x224 frame that is not HUD or edge).

Safety: with `invincible`, $037B (vanilla "Link takes no damage", see
Core/symbols.asm FormAnim_Flags) is held at 1 before every frame; with `refill_hp`
the current hearts $7EF36D are topped up to the max $7EF36C. Both are poked, so a
take never shows a death or low-health beep. They are promo staging, not gameplay
proof: never use them in a scene that checks combat balance.

Foes: sprite slots with $0DD0 >= 9 (active) whose type $0E20 is not a pickup or
town NPC. `fight` picks the nearest foe and keeps Link at a standoff distance:
approach on the dominant axis (diagonal when the other axis is far off), attack
when aligned and in range, back off when a foe is inside the retreat radius, and
sidestep when Link has not moved for a while (stuck on a wall or block).
"""
from __future__ import annotations

from dataclasses import dataclass, field

INVULN = 0x7E037B
HP, HP_MAX = 0x7EF36D, 0x7EF36C
MAGIC = 0x7EF36E
SPRITE_BASE, SPRITE_LEN = 0x7E0D00, 0x160  # $0D00..$0E5F: Y/X/YH/XH .. state .. type .. HP
SLOTS = 16
HUD_TOP = 40  # px; the Oracle HUD hearts/meter rows sit above this
DEFAULT_SAFE_AREA = (16, HUD_TOP, 240, 208)

# Same list as Scripts/Promo/combat_director.py NON_COMBAT_SPRITES, plus the Oracle
# followers and the ancilla-like props a take never wants Link to chase.
NON_COMBAT = frozenset({0x0B, 0x27, 0x30, 0x74, 0x75, 0xAC, 0xD8, 0xD9, 0xDA, 0xDB, 0xDC, 0xE3, 0xEB})

AXIS_BUTTON = {("x", 1): "Right", ("x", -1): "Left", ("y", 1): "Down", ("y", -1): "Up"}


@dataclass(frozen=True)
class Foe:
    slot: int
    kind: int
    x: int  # world, sprite top-left
    y: int
    hp: int
    state: int

    @property
    def cx(self):
        return self.x + 8

    @property
    def cy(self):
        return self.y + 8


@dataclass
class PromoConfig:
    invincible: bool = False
    refill_hp: bool = False
    refill_magic: bool = False
    safe_area: tuple = DEFAULT_SAFE_AREA
    max_offscreen_frames: int | None = None
    foe_buffer: int = 0  # px; frames with a foe closer than this are counted as crowded
    ignore: frozenset = frozenset()
    only: frozenset = frozenset()  # when set, only these sprite types count as foes

    @property
    def active(self):
        return self.invincible or self.refill_hp or self.refill_magic or self.max_offscreen_frames is not None \
            or self.foe_buffer > 0


@dataclass
class PromoStats:
    frames: int = 0
    offscreen_frames: int = 0
    crowded_frames: int = 0
    min_foe_distance: int | None = None
    hp_low: int | None = None
    first_offscreen: dict | None = None
    stills: list = field(default_factory=list)

    def report(self):
        return {"frames": self.frames, "offscreen_frames": self.offscreen_frames,
                "crowded_frames": self.crowded_frames, "min_foe_distance": self.min_foe_distance,
                "hp_low": self.hp_low, "first_offscreen": self.first_offscreen, "stills": self.stills}


def screen_pos(low: bytes):
    """Link's screen (x, y) from the $7E0000..$7E00FF block."""
    word = lambda o: low[o] | low[o + 1] << 8  # noqa: E731
    return (word(0x22) - word(0xE2)) & 0xFFFF, (word(0x20) - word(0xE8)) & 0xFFFF


def signed16(value):
    return value - 0x10000 if value & 0x8000 else value


def in_safe_area(sx, sy, area):
    """Link's 16x24 body (sprite origin at the head) fully inside area (x0, y0, x1, y1)."""
    sx, sy = signed16(sx), signed16(sy)
    x0, y0, x1, y1 = area
    return sx >= x0 and sy >= y0 and sx + 16 <= x1 and sy + 24 <= y1


def parse_foes(block: bytes, cfg: PromoConfig | None = None):
    """Foes from the $0D00..$0E5F block (16 slots per table)."""
    cfg = cfg or PromoConfig()
    out = []
    for i in range(SLOTS):
        state = block[0xDD0 - 0xD00 + i]
        kind = block[0xE20 - 0xD00 + i]
        if state < 9 or kind in NON_COMBAT or kind in cfg.ignore:
            continue
        if cfg.only and kind not in cfg.only:
            continue
        y = block[i] | block[0x20 + i] << 8
        x = block[0x10 + i] | block[0x30 + i] << 8
        out.append(Foe(i, kind, x, y, block[0xE50 - 0xD00 + i], state))
    return out


def link_center(x, y):
    return x + 8, y + 16


def distance(foe: Foe, lx, ly):
    cx, cy = link_center(lx, ly)
    return max(abs(foe.cx - cx), abs(foe.cy - cy))


def nearest(foes, lx, ly):
    return min(foes, key=lambda f: (distance(f, lx, ly), f.slot), default=None)


def facing_button(dx, dy):
    if abs(dx) >= abs(dy):
        return "Right" if dx > 0 else "Left"
    return "Down" if dy > 0 else "Up"


def toward(dx, dy, slack=8):
    """Buttons that move Link along (dx, dy); diagonal when the minor axis is > slack off."""
    major = facing_button(dx, dy)
    if major in ("Left", "Right") and abs(dy) > slack:
        return [major, "Down" if dy > 0 else "Up"]
    if major in ("Up", "Down") and abs(dx) > slack:
        return [major, "Right" if dx > 0 else "Left"]
    return [major]


AWAY = {"Left": "Right", "Right": "Left", "Up": "Down", "Down": "Up"}
SIDESTEP = {"Left": "Up", "Right": "Down", "Up": "Right", "Down": "Left"}


@dataclass
class FightPlan:
    standoff: int = 20   # px between Link's center and the foe's center when swinging
    reach: int = 10      # +/- px around standoff that counts as in range
    align: int = 10      # px off the minor axis that still counts as lined up
    retreat: int = 10    # px: closer than this, step back
    stuck_ticks: int = 8


def decide(foe: Foe | None, lx, ly, plan: FightPlan, stuck: int = 0):
    """One AI tick: ('idle'|'move'|'attack'|'retreat'|'sidestep', buttons)."""
    if foe is None:
        return "idle", []
    cx, cy = link_center(lx, ly)
    dx, dy = foe.cx - cx, foe.cy - cy
    dist = max(abs(dx), abs(dy))
    face = facing_button(dx, dy)
    minor = abs(dy) if face in ("Left", "Right") else abs(dx)
    if dist < plan.retreat:
        return "retreat", [AWAY[face]]
    if stuck >= plan.stuck_ticks:
        return "sidestep", [SIDESTEP[face]]
    if dist <= plan.standoff + plan.reach and minor <= plan.align:
        return "attack", [face]
    if dist <= plan.standoff + plan.reach:
        # in range but off-axis: line up on the minor axis only
        if face in ("Left", "Right"):
            return "move", ["Down" if dy > 0 else "Up"]
        return "move", ["Right" if dx > 0 else "Left"]
    return "move", toward(dx, dy)


def parse_promo(raw, where="promo"):
    """Validate the scene's top-level "promo" object into a PromoConfig."""
    from .scenefile import SceneError, _hex  # local: scenefile imports nothing from here

    if raw is None:
        return PromoConfig()
    if not isinstance(raw, dict):
        raise SceneError(f"{where}: expected an object")
    unknown = set(raw) - {"invincible", "refill_hp", "refill_magic", "safe_area", "max_offscreen_frames",
                          "foe_buffer", "ignore", "only"}
    if unknown:
        raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
    area = raw.get("safe_area", list(DEFAULT_SAFE_AREA))
    if not (isinstance(area, list) and len(area) == 4 and all(type(v) is int for v in area)
            and 0 <= area[0] < area[2] <= 256 and 0 <= area[1] < area[3] <= 224):
        raise SceneError(f"{where}.safe_area: expected [x0, y0, x1, y1] inside 256x224")
    limit = raw.get("max_offscreen_frames")
    if limit is not None and (type(limit) is not int or limit < 0):
        raise SceneError(f"{where}.max_offscreen_frames: expected a non-negative integer")
    buffer = raw.get("foe_buffer", 0)
    if type(buffer) is not int or not 0 <= buffer <= 256:
        raise SceneError(f"{where}.foe_buffer: expected 0..256")

    def kinds(key):
        values = raw.get(key, [])
        if not isinstance(values, list):
            raise SceneError(f"{where}.{key}: expected a list of sprite ids")
        out = {_hex(v, f"{where}.{key}") for v in values}
        if any(type(v) is not int or not 0 <= v <= 0xFF for v in out):
            raise SceneError(f"{where}.{key}: sprite ids are 0..255")
        return frozenset(out)

    for key in ("invincible", "refill_hp", "refill_magic"):
        if key in raw and not isinstance(raw[key], bool):
            raise SceneError(f"{where}.{key}: expected true/false")
    return PromoConfig(invincible=raw.get("invincible", False), refill_hp=raw.get("refill_hp", False),
                       refill_magic=raw.get("refill_magic", False), safe_area=tuple(area),
                       max_offscreen_frames=limit, foe_buffer=buffer, ignore=kinds("ignore"), only=kinds("only"))
