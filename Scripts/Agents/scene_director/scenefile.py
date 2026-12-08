"""Scene files (JSON) and the RAM expression language. Offline; no emulator.

A scene is one JSON object:

    {
      "scene": "house-walk",
      "description": "optional",
      "steps": [
        {"load": {"srm": "save.srm", "fixtures": ["grant.json"], "entrance": "0x2A"}},
        {"walk_to": {"x": 120, "y": 200}},
        {"ow_walk_to": {"x": 380, "y": 450, "area": "0x23"}},
        {"face": "up"},
        {"equip": "0x1C"},
        {"poke": {"writes": [{"addr": "0x7E0DD0", "type": "u8", "value": 0, "count": 16}]}},
        {"press": {"button": "Y", "frames": 2}},
        {"wait_until": {"expr": "u8(0x7E0010) == 7", "max_frames": 120}},
        {"check": {"expr": "room == 0x104", "label": "still in the house"}},
        {"hold": {"frames": 60}},
        {"record": "start"},
        {"snap": "hero-shot"},
        {"walk_path": {"points": [{"x": 120, "y": 200, "face": "up", "hold": 30, "snap": "north"}]}},
        {"fight": {"frames": 600, "attack": "B", "standoff": 20, "until": "foes == 0"}}
      ],
      "promo": {"invincible": true, "refill_hp": true, "safe_area": [16, 40, 240, 208],
                "max_offscreen_frames": 0, "foe_buffer": 12}
    }

Steps:
  load        First step only. "srm" cold-boots file 1 from a copied battery save;
              "state" loads a Mesen savestate instead. "fixtures" are existing fixture
              JSON files ({"writes": [{"addr", "type": u8|u16, "value"}]}), applied
              after the load with readback. Paths are relative to the scene file.
              "entrance" (0x00..0x84, optional) then loads that entrance with the
              oracle_cheats "reload" pokes and waits for module 7/9, submodule 0.
  walk_to     Room-local Link (x, y) as in goron97_cart_gate walk(): $22/$20 minus the
              room base. Optional: allow_doors, allow_hazard_edge, blocked [[col,row]...],
              clearance_px (room-local margin for controller stopping tolerance).
              The walker stops within 2 px (goron97 axis() tolerance).
              Underworld only (module 7); outdoors use ow_walk_to.
  ow_walk_to  Overworld (module 9) walk to area-local Link (x, y): world $22/$20 minus
              the area origin (campaign_atlas.overworld_origin; a large area's origin
              is its top-left screen, so x/y run 0..1023). Optional "area" ("0x23") names
              the area the point is in (default: the current one); when it is another
              area, Link is routed to the shared edge, pushed across, and re-planned
              in each new area until the goal area is reached. Routing is BFS on a 4 px
              lattice over the live map16 buffer $7E2000 and the ROM Tile16/Tile8
              tables (scene_director/ow_pathfind.py, shared with
              Tests/native/magic_bean_network_proof.py): only the bean proof's walkable
              Tile8 behaviors count, so walls, ledges, deep water and door tiles are
              avoided. Waypoints are smoothed into diagonal two-axis holds where the
              whole diagonal is clear. Link moves in 1-4 frame D-pad holds; 12 still
              frames mark a stall, which blocks the 16 px ahead and re-plans.
              Options: "tolerance" (px, default 4), "nearest" (accept the closest
              reachable point, default false), "smooth" (default true),
              "max_replans" (default 16), "max_frames" (default 7200). result.json
              "walks" gets the legs, crossings and stalls.
  face      up|down|left|right: a one-frame D-pad tap (sets $2F; may nudge Link 1-2 px).
  equip       Item id (e.g. "0x1C" Bombchu): Start, Right until $0202 is the item, Start
              (new_items_prototype.equip by controller, so the HUD updates natively).
  poke        {"writes": [{"addr", "type"?, "value", "count"?}]}: fixture-format RAM
              writes with readback; "count" repeats a u8/u16 write over consecutive cells.
  press       {"button": "Y" | ["A","Up"], "frames": N (default 2)}, then 2 neutral frames.
  wait_until  {"expr", "max_frames"}: advance neutral frames until expr is true; fails otherwise.
  check       {"expr", "label"?}: fails the scene (nonzero exit) when false.
  hold        {"frames": N, "button"?}: hold a button, or nothing, for N frames.
  record      "start" | "stop". Between them Mesen records its native AVI + WAV (1-frame
              advances); the runner muxes them to mp4 with audio. Without "stop",
              recording runs to the end.
  snap        "name" or {"name"}: save the current frame as stills/NN-name.png (promo stills).
  walk_path   {"points": [{"x", "y", "face"?, "hold"?, "snap"?}, ...], "clearance_px"?,
              "allow_doors"?}: walk_to each point in turn; at each, optionally face a
              direction, hold still N frames and save a still. One take, several angles.
  fight       {"frames": N, "attack"?: "B", "until"?: expr, "standoff"?: 20, "reach"?: 10,
              "align"?: 10, "retreat"?: 10, "swing_frames"?: 2, "recover"?: 8,
              "charge"?: frames, "only"?: [sprite ids], "min_attacks"?: 0}: enemy-aware
              movement (Scripts/Agents/scene_director/promo.py decide()): approach the
              nearest foe, line up, attack in range, back off when crowded, sidestep when
              stuck. Ends when "until" is true, no foe is left, or after N frames.
              "charge" holds the attack button that many frames first (spin attack,
              Goron roll) and releases it in range.

Top-level "promo" (optional, see promo.py): {"invincible", "refill_hp", "refill_magic",
"safe_area": [x0,y0,x1,y1], "max_offscreen_frames", "foe_buffer", "ignore", "only"}.
Applied before every frame; result.json gets a "promo" report (frames with Link outside
the safe area, frames with a foe inside foe_buffer, closest foe, lowest HP, stills).

Top-level "watch" (optional): {name: expr}, up to 32, evaluated after every frame
and logged as "watch" in frames.jsonl (diagnostics only; never changes the run).

Expressions: integers, + - * // % & | ^ << >> ~, comparisons, and/or/not,
u8(addr), u16(addr), and names: room lx ly x y layer module submodule hp frame
indoors dir sx sy (Link on screen) foes (active foe count) near (px to the nearest foe,
999 when none). No other names, calls or attributes are accepted.
"""
from __future__ import annotations

import ast
import json
import operator
import re
from dataclasses import dataclass
from pathlib import Path

BUTTONS = frozenset({"A", "B", "X", "Y", "L", "R", "Start", "Select", "Up", "Down", "Left", "Right"})
DIRECTIONS = {"up": "Up", "down": "Down", "left": "Left", "right": "Right"}
STEP_KINDS = ("load", "walk_to", "ow_walk_to", "face", "equip", "poke", "press", "wait_until", "check", "hold", "record",
              "snap", "walk_path", "fight", "rocs_cape_jump", "rocs_cape_glide", "gust_jar_suck",
              "gust_jar_fire", "face_target")
NAMES = frozenset({"room", "lx", "ly", "x", "y", "z", "pit", "nmi", "cape_state", "gust_state",
                   "layer", "module", "submodule", "hp", "frame",
                   "indoors", "dir", "sx", "sy", "foes", "near"})
_ITEM_NAMES = {
    "bow": 0x01, "boomerang": 0x02, "hookshot": 0x03, "bombs": 0x04, "powder": 0x05, "bottle1": 0x06,
    "hammer": 0x07, "lamp": 0x08, "fire_rod": 0x09, "ice_rod": 0x0A, "mirror": 0x0B, "bottle2": 0x0C,
    "ocarina": 0x0D, "book": 0x0E, "somaria": 0x0F, "fishing_rod": 0x10,
    "rocs_feather": 0x11, "rocs_cape": 0x11, "feather": 0x11, "cape": 0x11, "bottle3": 0x12,
    "portal_rod": 0x19, "goldstar": 0x1A, "byrna": 0x1B, "bombchu": 0x1C,
    "gust_jar": 0x1D, "gust": 0x1D, "beetle": 0x1F, "switch_hook": 0x20, "lens": 0x21, "tempest_harp": 0x22,
}
_CARRIER_PRESETS = frozenset({"mother", "gale", "pad"})
_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]*")
MAX_FRAMES = 36000  # ten minutes at 60 fps; scenes are short takes


class SceneError(ValueError):
    """Malformed scene file or expression."""


_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.BitAnd: operator.and_,
        ast.BitOr: operator.or_, ast.BitXor: operator.xor, ast.LShift: operator.lshift,
        ast.RShift: operator.rshift}
_CMP = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
        ast.Gt: operator.gt, ast.GtE: operator.ge}
_UNARY = {ast.USub: operator.neg, ast.Invert: operator.invert, ast.Not: operator.not_,
          ast.UAdd: operator.pos}
_READERS = {"u8": 1, "u16": 2}


class Expr:
    """A validated RAM expression. Evaluate with a reader(addr, size) and a names dict."""

    def __init__(self, text: str):
        if not isinstance(text, str) or not text.strip():
            raise SceneError("expression must be a non-empty string")
        self.text = text
        try:
            self.tree = ast.parse(text, mode="eval").body
        except SyntaxError as error:
            raise SceneError(f"bad expression {text!r}: {error.msg}") from None
        self._validate(self.tree)

    def _validate(self, node):
        if isinstance(node, ast.Constant):
            if type(node.value) not in (int, bool):
                raise SceneError(f"{self.text!r}: only integer constants allowed")
        elif isinstance(node, ast.Name):
            if node.id not in NAMES:
                raise SceneError(f"{self.text!r}: unknown name {node.id!r}; allowed {sorted(NAMES)}")
        elif isinstance(node, ast.Call):
            if not (isinstance(node.func, ast.Name) and node.func.id in _READERS
                    and len(node.args) == 1 and not node.keywords):
                raise SceneError(f"{self.text!r}: only u8(addr) and u16(addr) calls allowed")
            self._validate(node.args[0])
        elif isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            self._validate(node.left)
            self._validate(node.right)
        elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            self._validate(node.operand)
        elif isinstance(node, ast.BoolOp):
            for value in node.values:
                self._validate(value)
        elif isinstance(node, ast.Compare) and all(type(op) in _CMP for op in node.ops):
            self._validate(node.left)
            for value in node.comparators:
                self._validate(value)
        else:
            raise SceneError(f"{self.text!r}: unsupported syntax {type(node).__name__}")

    def evaluate(self, read, names):
        def ev(node):
            if isinstance(node, ast.Constant):
                return int(node.value)
            if isinstance(node, ast.Name):
                return int(names[node.id])
            if isinstance(node, ast.Call):
                return int(read(ev(node.args[0]), _READERS[node.func.id]))
            if isinstance(node, ast.BinOp):
                return _BIN[type(node.op)](ev(node.left), ev(node.right))
            if isinstance(node, ast.UnaryOp):
                return int(_UNARY[type(node.op)](ev(node.operand)))
            if isinstance(node, ast.BoolOp):
                values = (ev(v) for v in node.values)
                return int(all(values) if isinstance(node.op, ast.And) else any(values))
            left = ev(node.left)
            for op, comp in zip(node.ops, node.comparators):
                right = ev(comp)
                if not _CMP[type(op)](left, right):
                    return 0
                left = right
            return 1
        return ev(self.tree)


@dataclass
class Step:
    index: int
    kind: str
    args: dict

    def label(self):
        return f"step {self.index} {self.kind}"


@dataclass
class Scene:
    name: str
    path: Path
    steps: list
    description: str = ""
    watch: dict = None  # name -> Expr, logged every frame in frames.jsonl
    promo: object = None  # promo.PromoConfig

    @property
    def load(self):
        return self.steps[0] if self.steps and self.steps[0].kind == "load" else None

    def uses_record(self):
        return any(step.kind == "record" for step in self.steps)


def _int(value, where, low=None, high=None):
    if type(value) is not int:
        raise SceneError(f"{where}: expected integer, got {value!r}")
    if (low is not None and value < low) or (high is not None and value > high):
        raise SceneError(f"{where}: {value} outside {low}..{high}")
    return value


def _hex(value, where):
    """Accept 28 or "0x1C" (scene files use hex strings for RAM and item ids)."""
    if isinstance(value, str):
        try:
            return int(value, 0)
        except ValueError:
            raise SceneError(f"{where}: bad integer {value!r}") from None
    return value


def _buttons(value, where):
    items = value if isinstance(value, list) else [value]
    if not items or any(item not in BUTTONS for item in items):
        raise SceneError(f"{where}: buttons must be from {sorted(BUTTONS)}, got {value!r}")
    return ",".join(items)


def _path(base: Path, value, where):
    if not isinstance(value, str) or not value:
        raise SceneError(f"{where}: expected a path string")
    path = Path(value).expanduser()
    return path if path.is_absolute() else (base / path).resolve()


def _item_id(value, where):
    if isinstance(value, str):
        slug = value.strip().lower().replace("-", "_").replace(" ", "_").replace("'", "")
        if slug in _ITEM_NAMES:
            return _ITEM_NAMES[slug]
    return _int(_hex(value, where), where, 1, 0xFF)


def _dir_or_buttons(value, where):
    if value is None:
        return None
    if isinstance(value, str):
        low = value.strip().lower()
        if low in DIRECTIONS:
            return low
        return _buttons(value, where)
    if isinstance(value, list) and value:
        out = []
        for entry in value:
            if isinstance(entry, str) and entry.strip().lower() in DIRECTIONS:
                out.append(DIRECTIONS[entry.strip().lower()])
            else:
                out.append(_buttons(entry, where))
        return out
    raise SceneError(f"{where}: expected direction or button list, got {value!r}")


def _slot_button(value, where, default="Y"):
    raw = default if value is None else value
    if not isinstance(raw, str) or raw.strip().upper() not in ("Y", "X"):
        raise SceneError(f"{where}: button must be 'Y' or 'X', got {value!r}")
    return raw.strip().upper()


def _target_spec(value, where):
    if value is None:
        return None
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _CARRIER_PRESETS or low in DIRECTIONS:
            return low
        raise SceneError(f"{where}: unknown carrier/direction {value!r}")
    if isinstance(value, list) and len(value) == 2 and all(type(v) is int for v in value):
        return [value[0], value[1]]
    if isinstance(value, dict):
        allowed = {"name", "x", "y", "x_addr", "y_addr", "ride_addr", "ride_value",
                   "y_offset", "radius_x", "radius_y", "sprite_slot", "sprite_type"}
        unknown = set(value) - allowed
        if unknown:
            raise SceneError(f"{where}: unknown target keys {sorted(unknown)}")
        out = dict(value)
        for k in ("x_addr", "y_addr", "ride_addr", "sprite_type"):
            if k in out and out[k] is not None:
                out[k] = _int(_hex(out[k], f"{where}.{k}"), f"{where}.{k}", 0, 0xFFFFFF)
        return out
    raise SceneError(f"{where}: expected carrier preset, [x, y], or target object")


def _normalize(index, kind, raw, base: Path):
    where = f"step {index} {kind}"
    if kind == "load":
        if not isinstance(raw, dict) or ("srm" in raw) == ("state" in raw):
            raise SceneError(f"{where}: give exactly one of 'srm' or 'state'")
        unknown = set(raw) - {"srm", "state", "fixtures", "entrance"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        out = {k: _path(base, raw[k], where) for k in ("srm", "state") if k in raw}
        fixtures = raw.get("fixtures", [])
        if not isinstance(fixtures, list):
            raise SceneError(f"{where}: fixtures must be a list")
        out["fixtures"] = [_path(base, f, where) for f in fixtures]
        if "entrance" in raw:
            out["entrance"] = _int(_hex(raw["entrance"], where + ".entrance"), where + ".entrance", 0, 0x84)
        return out
    if kind == "walk_to":
        if not isinstance(raw, dict):
            raise SceneError(f"{where}: expected {{'x': .., 'y': ..}}")
        unknown = set(raw) - {"x", "y", "allow_doors", "allow_hazard_edge", "blocked", "clearance_px"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        blocked = raw.get("blocked", [])
        if not all(isinstance(c, list) and len(c) == 2 and all(type(v) is int for v in c) for c in blocked):
            raise SceneError(f"{where}: blocked must be [[col,row], ...]")
        return {"x": _int(raw.get("x"), where + ".x", 0, 511), "y": _int(raw.get("y"), where + ".y", -8, 511),
                "allow_doors": bool(raw.get("allow_doors", False)),
                "allow_hazard_edge": bool(raw.get("allow_hazard_edge", False)),
                "clearance_px": _int(raw.get("clearance_px", 0), where + ".clearance_px", 0, 511),
                "blocked": [tuple(c) for c in blocked]}
    if kind == "ow_walk_to":
        if not isinstance(raw, dict):
            raise SceneError(f"{where}: expected {{'x': .., 'y': ..}}")
        unknown = set(raw) - {"x", "y", "area", "tolerance", "nearest", "smooth", "max_replans", "max_frames"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        area = raw.get("area")
        return {"x": _int(raw.get("x"), where + ".x", 0, 1023), "y": _int(raw.get("y"), where + ".y", -8, 1023),
                "area": None if area is None else _int(_hex(area, where + ".area"), where + ".area", 0, 0xBF),
                "tolerance": _int(raw.get("tolerance", 4), where + ".tolerance", 1, 64),
                "nearest": bool(raw.get("nearest", False)),
                "smooth": bool(raw.get("smooth", True)),
                "max_replans": _int(raw.get("max_replans", 16), where + ".max_replans", 0, 200),
                "max_frames": _int(raw.get("max_frames", 7200), where + ".max_frames", 1, MAX_FRAMES)}
    if kind == "face":
        value = raw.get("dir") if isinstance(raw, dict) else raw
        if value not in DIRECTIONS:
            raise SceneError(f"{where}: direction must be one of {sorted(DIRECTIONS)}")
        return {"dir": value, "button": DIRECTIONS[value]}
    if kind == "equip":
        if isinstance(raw, dict):
            unknown = set(raw) - {"item", "button", "method"}
            if unknown:
                raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
            out = {"item": _item_id(raw.get("item"), where + ".item")}
            if "button" in raw:
                out["button"] = _slot_button(raw["button"], where + ".button")
            if "method" in raw:
                method = str(raw["method"]).strip().lower()
                if method not in ("auto", "menu", "poke"):
                    raise SceneError(f"{where}.method: expected auto|menu|poke")
                out["method"] = method
            return out
        return {"item": _item_id(raw, where + ".item")}
    if kind == "poke":
        if not isinstance(raw, dict) or set(raw) != {"writes"}:
            raise SceneError(f"{where}: expected {{'writes': [...]}}")
        return {"writes": parse_writes(raw["writes"], where, allow_count=True)}
    if kind == "press":
        if not isinstance(raw, dict) or "button" not in raw:
            raise SceneError(f"{where}: expected {{'button': .., 'frames': N}}")
        return {"button": _buttons(raw["button"], where),
                "frames": _int(raw.get("frames", 2), where + ".frames", 1, MAX_FRAMES)}
    if kind in ("wait_until", "check"):
        if not isinstance(raw, dict) or "expr" not in raw:
            raise SceneError(f"{where}: expected {{'expr': ..}}")
        out = {"expr": Expr(raw["expr"]), "label": str(raw.get("label", raw["expr"]))}
        if kind == "wait_until":
            out["max_frames"] = _int(raw.get("max_frames"), where + ".max_frames", 1, MAX_FRAMES)
            if "abort_on_death" in raw:
                out["abort_on_death"] = bool(raw["abort_on_death"])
            if "abort_on_pit" in raw:
                out["abort_on_pit"] = bool(raw["abort_on_pit"])
            if "abort_on_softlock_frames" in raw:
                out["abort_on_softlock_frames"] = _int(raw["abort_on_softlock_frames"],
                                                       where + ".abort_on_softlock_frames", 0, MAX_FRAMES)
        return out
    if kind == "hold":
        if not isinstance(raw, dict):
            raise SceneError(f"{where}: expected {{'frames': N}}")
        button = raw.get("button")
        return {"frames": _int(raw.get("frames"), where + ".frames", 1, MAX_FRAMES),
                "button": _buttons(button, where) if button else ""}
    if kind == "record":
        value = raw.get("action") if isinstance(raw, dict) else raw
        if value not in ("start", "stop"):
            raise SceneError(f"{where}: expected 'start' or 'stop'")
        return {"action": value}
    if kind == "snap":
        value = raw.get("name") if isinstance(raw, dict) else raw
        if not isinstance(value, str) or not _SLUG.fullmatch(value):
            raise SceneError(f"{where}: name must match [a-z0-9][a-z0-9_-]*")
        return {"name": value}
    if kind == "walk_path":
        if not isinstance(raw, dict) or not isinstance(raw.get("points"), list) or not raw["points"]:
            raise SceneError(f"{where}: expected {{'points': [{{'x', 'y'}}, ...]}}")
        unknown = set(raw) - {"points", "clearance_px", "allow_doors", "allow_hazard_edge"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        points = []
        for i, point in enumerate(raw["points"]):
            at = f"{where}.points[{i}]"
            if not isinstance(point, dict) or set(point) - {"x", "y", "face", "hold", "snap"}:
                raise SceneError(f"{at}: expected {{'x', 'y', 'face'?, 'hold'?, 'snap'?}}")
            walk = _normalize(index, "walk_to", {"x": point.get("x"), "y": point.get("y"),
                                                 **{k: raw[k] for k in ("clearance_px", "allow_doors",
                                                                        "allow_hazard_edge") if k in raw}}, base)
            if "face" in point and point["face"] not in DIRECTIONS:
                raise SceneError(f"{at}.face: one of {sorted(DIRECTIONS)}")
            if "snap" in point and not (isinstance(point["snap"], str) and _SLUG.fullmatch(point["snap"])):
                raise SceneError(f"{at}.snap: name must match [a-z0-9][a-z0-9_-]*")
            points.append({"walk": walk, "face": point.get("face"),
                           "hold": _int(point.get("hold", 0), at + ".hold", 0, MAX_FRAMES),
                           "snap": point.get("snap")})
        return {"points": points}
    if kind == "fight":
        if not isinstance(raw, dict):
            raise SceneError(f"{where}: expected {{'frames': N, ...}}")
        unknown = set(raw) - {"frames", "attack", "until", "standoff", "reach", "align", "retreat",
                              "swing_frames", "recover", "charge", "only", "min_attacks"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        only = raw.get("only", [])
        if not isinstance(only, list):
            raise SceneError(f"{where}.only: expected a list of sprite ids")
        only = frozenset(_int(_hex(v, where + ".only"), where + ".only", 0, 0xFF) for v in only)
        return {"frames": _int(raw.get("frames"), where + ".frames", 1, MAX_FRAMES),
                "attack": _buttons(raw.get("attack", "B"), where + ".attack"),
                "until": Expr(raw["until"]) if "until" in raw else None,
                "standoff": _int(raw.get("standoff", 20), where + ".standoff", 0, 128),
                "reach": _int(raw.get("reach", 10), where + ".reach", 0, 64),
                "align": _int(raw.get("align", 10), where + ".align", 0, 64),
                "retreat": _int(raw.get("retreat", 10), where + ".retreat", 0, 128),
                "swing_frames": _int(raw.get("swing_frames", 2), where + ".swing_frames", 1, 120),
                "recover": _int(raw.get("recover", 8), where + ".recover", 0, 240),
                "charge": _int(raw.get("charge", 0), where + ".charge", 0, 600),
                "only": only,
                "min_attacks": _int(raw.get("min_attacks", 0), where + ".min_attacks", 0, 999)}
    if kind == "rocs_cape_jump":
        if not isinstance(raw, dict):
            raise SceneError(f"{where}: expected an object")
        unknown = set(raw) - {"button", "dir", "hold_frames", "wait_landing", "max_air_frames",
                              "pit_safe", "require_safe_landing", "carrier", "auto_equip", "equip_method"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        return {
            "button": _slot_button(raw.get("button", "X"), where + ".button", default="X"),
            "dir": _dir_or_buttons(raw.get("dir"), where + ".dir"),
            "hold_frames": _int(raw.get("hold_frames", 6), where + ".hold_frames", 1, 60),
            "wait_landing": bool(raw.get("wait_landing", True)),
            "max_air_frames": _int(raw.get("max_air_frames", 90), where + ".max_air_frames", 1, 600),
            "pit_safe": bool(raw.get("pit_safe", True)),
            "require_safe_landing": bool(raw.get("require_safe_landing", False)),
            "carrier": _target_spec(raw.get("carrier"), where + ".carrier"),
            "auto_equip": bool(raw.get("auto_equip", False)),
            "equip_method": str(raw.get("equip_method", "auto")).lower(),
        }
    if kind == "rocs_cape_glide":
        if not isinstance(raw, dict):
            raise SceneError(f"{where}: expected an object")
        unknown = set(raw) - {"button", "dir", "glide_frames", "steer", "wait_landing", "max_frames",
                              "pit_safe", "require_safe_landing", "require_glide", "carrier",
                              "auto_equip", "equip_method"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        steer = raw.get("steer")
        if isinstance(steer, list) and steer and isinstance(steer[0], dict):
            norm_steer = []
            for i, entry in enumerate(steer):
                if not isinstance(entry, dict) or "frame" not in entry:
                    raise SceneError(f"{where}.steer[{i}]: expected {{'frame': N, 'dir': ..}}")
                norm_steer.append({
                    "frame": _int(entry["frame"], f"{where}.steer[{i}].frame", 0, 600),
                    "dir": _dir_or_buttons(entry.get("dir"), f"{where}.steer[{i}].dir"),
                })
            steer = norm_steer
        elif steer is not None:
            steer = _dir_or_buttons(steer, where + ".steer")
        return {
            "button": _slot_button(raw.get("button", "X"), where + ".button", default="X"),
            "dir": _dir_or_buttons(raw.get("dir"), where + ".dir"),
            "glide_frames": _int(raw.get("glide_frames", 34), where + ".glide_frames", 1, 240),
            "steer": steer,
            "wait_landing": bool(raw.get("wait_landing", True)),
            "max_frames": _int(raw.get("max_frames", 140), where + ".max_frames", 1, 600),
            "pit_safe": bool(raw.get("pit_safe", True)),
            "require_safe_landing": bool(raw.get("require_safe_landing", False)),
            "require_glide": bool(raw.get("require_glide", False)),
            "carrier": _target_spec(raw.get("carrier"), where + ".carrier"),
            "auto_equip": bool(raw.get("auto_equip", False)),
            "equip_method": str(raw.get("equip_method", "auto")).lower(),
        }
    if kind == "gust_jar_suck":
        if not isinstance(raw, dict):
            raise SceneError(f"{where}: expected an object")
        unknown = set(raw) - {"button", "dir", "target", "max_frames", "min_frames", "target_tier",
                              "stop_on_capture", "puff_watch_addr", "release_after", "auto_equip",
                              "equip_method", "face_method"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        puff_addr = raw.get("puff_watch_addr")
        if puff_addr is not None:
            puff_addr = _int(_hex(puff_addr, where + ".puff_watch_addr"), where + ".puff_watch_addr", 0x7E0000, 0x7FFFFF)
        target_tier = raw.get("target_tier")
        if target_tier is not None:
            target_tier = _int(target_tier, where + ".target_tier", 1, 3)
        return {
            "button": _slot_button(raw.get("button", "Y"), where + ".button", default="Y"),
            "dir": _dir_or_buttons(raw.get("dir"), where + ".dir"),
            "target": _target_spec(raw.get("target"), where + ".target"),
            "max_frames": _int(raw.get("max_frames", 90), where + ".max_frames", 1, 600),
            "min_frames": _int(raw.get("min_frames", 8), where + ".min_frames", 0, 600),
            "target_tier": target_tier,
            "stop_on_capture": bool(raw.get("stop_on_capture", True)),
            "puff_watch_addr": puff_addr,
            "release_after": bool(raw.get("release_after", False)),
            "auto_equip": bool(raw.get("auto_equip", False)),
            "equip_method": str(raw.get("equip_method", "auto")).lower(),
            "face_method": str(raw.get("face_method", "input")).lower(),
        }
    if kind == "gust_jar_fire":
        if not isinstance(raw, dict):
            raise SceneError(f"{where}: expected an object")
        unknown = set(raw) - {"button", "dir", "target", "tap_frames", "wait_wave_end", "max_frames", "face_method"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        return {
            "button": _slot_button(raw.get("button", "Y"), where + ".button", default="Y"),
            "dir": _dir_or_buttons(raw.get("dir"), where + ".dir"),
            "target": _target_spec(raw.get("target"), where + ".target"),
            "tap_frames": _int(raw.get("tap_frames", 6), where + ".tap_frames", 1, 60),
            "wait_wave_end": bool(raw.get("wait_wave_end", True)),
            "max_frames": _int(raw.get("max_frames", 45), where + ".max_frames", 1, 240),
            "face_method": str(raw.get("face_method", "input")).lower(),
        }
    if kind == "face_target":
        if isinstance(raw, str):
            return {"target": _target_spec(raw, where), "method": "input", "verify": False}
        if not isinstance(raw, dict):
            raise SceneError(f"{where}: expected target name or object")
        unknown = set(raw) - {"target", "carrier", "x", "y", "method", "verify"}
        if unknown:
            raise SceneError(f"{where}: unknown keys {sorted(unknown)}")
        if "x" in raw and "y" in raw:
            tgt = [_int(raw["x"], where + ".x"), _int(raw["y"], where + ".y")]
        else:
            tgt = _target_spec(raw.get("target", raw.get("carrier")), where + ".target")
        if tgt is None:
            raise SceneError(f"{where}: give 'target', 'carrier', or 'x'/'y'")
        method = str(raw.get("method", "input")).lower()
        if method not in ("input", "poke"):
            raise SceneError(f"{where}.method: expected input|poke")
        return {"target": tgt, "method": method, "verify": bool(raw.get("verify", False))}
    raise SceneError(f"{where}: unknown step kind")


def parse_scene(data: dict, path: Path) -> Scene:
    if not isinstance(data, dict):
        raise SceneError("scene file must be a JSON object")
    unknown = set(data) - {"scene", "description", "steps", "version", "watch", "promo"}
    if unknown:
        raise SceneError(f"unknown top-level keys {sorted(unknown)}")
    if data.get("version", 1) != 1:
        raise SceneError("only scene version 1 is supported")
    name = data.get("scene")
    if not isinstance(name, str) or not name:
        raise SceneError("'scene' must name the scene")
    raw_steps = data.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise SceneError("'steps' must be a non-empty list")
    steps = []
    for index, raw in enumerate(raw_steps):
        if not isinstance(raw, dict) or len(raw) != 1:
            raise SceneError(f"step {index}: each step is one {{kind: args}} object")
        (kind, args), = raw.items()
        if kind not in STEP_KINDS:
            raise SceneError(f"step {index}: unknown kind {kind!r}; allowed {list(STEP_KINDS)}")
        if kind == "load" and index != 0:
            raise SceneError(f"step {index}: load must be the first step")
        steps.append(Step(index, kind, _normalize(index, kind, args, path.parent)))
    raw_watch = data.get("watch", {})
    if not isinstance(raw_watch, dict) or len(raw_watch) > 32:
        raise SceneError("'watch' must be an object of at most 32 {name: expr}")
    watch = {}
    for key, text in raw_watch.items():
        try:
            watch[str(key)] = Expr(text)
        except SceneError as error:
            raise SceneError(f"watch {key}: {error}") from None
    from .promo import parse_promo
    return Scene(name=name, path=path, steps=steps, description=str(data.get("description", "")),
                 watch=watch, promo=parse_promo(data.get("promo")))


def load_scene(path) -> Scene:
    path = Path(path).resolve()
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        raise SceneError(f"{path}: invalid JSON: {error}") from None
    return parse_scene(data, path)


def parse_writes(writes, where, allow_count=False):
    """[{"addr": "0x7EF3AD", "type": "u8", "value": 1, "count"?: N}] -> [(addr, kind, value)]."""
    if not isinstance(writes, list) or not writes:
        raise SceneError(f"{where}: needs a non-empty 'writes' list")
    out = []
    for i, write in enumerate(writes):
        if not isinstance(write, dict):
            raise SceneError(f"{where}: write {i}: expected an object")
        kind = write.get("type", "u8")
        if kind not in ("u8", "u16"):
            raise SceneError(f"{where}: write {i}: type must be u8 or u16")
        addr = _hex(write.get("addr"), f"{where}: write {i}")
        value = _hex(write.get("value"), f"{where}: write {i}")
        if type(addr) is not int or type(value) is not int or not 0 <= value < (256 if kind == "u8" else 65536):
            raise SceneError(f"{where}: write {i}: bad addr/value")
        if "count" in write and not allow_count:
            raise SceneError(f"{where}: write {i}: count is only allowed in poke steps")
        count = _int(write.get("count", 1), f"{where}: write {i}.count", 1, 256)
        size = 1 if kind == "u8" else 2
        if allow_count and not 0x7E0000 <= addr <= 0x800000 - count * size:
            raise SceneError(f"{where}: write {i}: {addr:#x} is outside WRAM $7E0000-$7FFFFF")
        out.extend((addr + n * size, kind, value) for n in range(count))
    return out


def load_fixture(path: Path):
    """Existing fixture JSON: {"writes": [{"addr": "0x7EF3AD", "type": "u8", "value": 1}]}."""
    data = json.loads(Path(path).read_text())
    return parse_writes(data.get("writes") if isinstance(data, dict) else None, str(path))
