"""Tile router for Link on the overworld (module 9), from ROM bytes plus live WRAM.

Extracted from Tests/native/magic_bean_network_proof.py `OverworldTiles` (that
proof now imports this module), so the bean proof and the scene director share
one router.

Sources:
  Tile attribute: Overworld_GetTileTypeAtLocation_Fast (Overworld/tile_type_fast.asm),
    world 0 path ($8A < $40, outdoors). Over the live map16 buffer $7E2000 (0x2000
    bytes, row-major for the loaded area) the offset is
    (((py - $0708) & $070A) << 3) | (((px >> 3) - $070C) & $070E); the map16 id
    picks a Tile16 word from Oracle_Map16Definitions (the build's .sym; the code
    reads it as !OOST_WORLD0_MAP16_FAST), whose low 9 bits index the Tile8
    behavior table: vanilla OverworldTileTypes $0E9459, or Oracle_WaywardTileTypes
    on area $23, and $08 (deep water) for Tile8 $153 on swamp areas $2E/$2F.
    (The bean proof's old $5180D9/$3495C1 pointer chain no longer matches the
    build: it decoded Loom Beach as mostly solid on 2026-12-08.)
  Area geometry: ZSCustomOverworld AreaSizeCheck (Overworld/ZSCustomOverworld.asm)
    sets $0708 = area top Y, $070C = area left X >> 3, $070A = Y mask
    ($01F0 small/wide, $03F0 large/tall) and $070E = X mask ($003E small/tall,
    $007E large/wide). The area is therefore (($070E + 2) << 3) px wide and
    ($070A + $10) px tall, with its top-left at ($070C << 3, $0708).
  Area-local coordinates: Link world $22/$20 minus the area origin, the same origin
    as Scripts/QA/campaign_atlas.overworld_origin (8x8 grid of 512 px screens).

Nodes sit on a 4 px lattice of absolute world coordinates. A node (x, y) is Link's
$22/$20; it fits when every probe (x + dx, y + dy) has a walkable attribute.
"""
from __future__ import annotations

import collections
import re
from dataclasses import dataclass, field
from pathlib import Path

# Walkable Tile8 behaviors: the set the magic bean proof walked live on Oracle
# overworld routes. Every other behavior (doors, ledges, deep water, walls) is solid.
WALK_ATTRS = frozenset({0x00, 0x04, 0x09, 0x22, 0x40, 0x48})
STEP = 4
# The bean proof's four inset corners of Link's 16x16 body (X..X+15, Y+8..Y+23).
CORNER_PROBES = tuple((dx, dy) for dx in (1, 14) for dy in (9, 22))
# Corners plus edge midpoints: an 8 px solid tile cannot hide between two probes.
BODY_PROBES = tuple((dx, dy) for dx in (1, 8, 14) for dy in (9, 16, 22))
SIDES = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}

OVERWORLD_TILE_TYPES = 0x0E9459  # vanilla OverworldTileTypes (SNES $0E9459 / $8E9459)
MAP16_SYMBOL = "Oracle_Map16Definitions"
AREA_TYPE_SYMBOLS = {0x23: "Oracle_WaywardTileTypes"}
SWAMP_AREAS, SWAMP_BOG_TILE8, DEEP_WATER = (0x2E, 0x2F), 0x153, 0x08
_SYM_LINE = re.compile(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)")


class NoRouteError(RuntimeError):
    """No overworld route for Link."""


@dataclass(frozen=True)
class TileTables:
    """PC offsets of the attribute tables Overworld_GetTileTypeAtLocation_Fast reads."""
    map16: int
    types: int
    area_types: dict = field(default_factory=dict)

    @classmethod
    def from_symbols(cls, sym_path) -> "TileTables":
        """Resolve from an asar/wla .sym ("BB:AAAA Name") written beside the ROM."""
        found = {}
        wanted = {MAP16_SYMBOL, *AREA_TYPE_SYMBOLS.values()}
        for line in Path(sym_path).read_text(errors="replace").splitlines():
            m = _SYM_LINE.match(line.strip())
            if m and m.group(3) in wanted:
                found[m.group(3)] = lorom_pc((int(m.group(1), 16) << 16) | int(m.group(2), 16))
        if MAP16_SYMBOL not in found:
            raise NoRouteError(f"{sym_path}: no {MAP16_SYMBOL} symbol; cannot decode overworld tiles")
        return cls(map16=found[MAP16_SYMBOL], types=lorom_pc(OVERWORLD_TILE_TYPES),
                   area_types={area: found[name] for area, name in AREA_TYPE_SYMBOLS.items() if name in found})

    @classmethod
    def for_rom(cls, rom_path) -> "TileTables":
        """Tables for a built ROM, from the .sym the build wrote next to it."""
        sym = Path(rom_path).with_suffix(".sym")
        if not sym.is_file():
            raise NoRouteError(f"{sym} not found: overworld routing needs the build's symbol file "
                               f"beside {Path(rom_path).name}")
        return cls.from_symbols(sym)


def lorom_pc(snes: int) -> int:
    return ((snes >> 16) & 0x7F) * 0x8000 + (snes & 0x7FFF)


def area_origin(area: int) -> tuple[int, int]:
    """World pixel origin of an overworld screen (campaign_atlas.overworld_origin)."""
    local = area & 0x3F
    return (local % 8) * 512, (local // 8) * 512


@dataclass(frozen=True)
class AreaFrame:
    """The loaded area's geometry, from WRAM $0708/$070A/$070C/$070E."""
    v0708: int
    v070A: int
    v070C: int
    v070E: int

    @property
    def origin(self) -> tuple[int, int]:
        return self.v070C << 3, self.v0708

    @property
    def size(self) -> tuple[int, int]:
        return (self.v070E + 2) << 3, self.v070A + 0x10

    def contains(self, x: int, y: int) -> bool:
        (x0, y0), (w, h) = self.origin, self.size
        return x0 <= x < x0 + w and y0 <= y < y0 + h

    def link_bounds(self) -> tuple[int, int, int, int]:
        """Inclusive Link $22/$20 range whose body probes stay inside the area."""
        (x0, y0), (w, h) = self.origin, self.size
        return x0, y0 - 8, x0 + w - 16, y0 + h - 24

    def exit_side(self, x: int, y: int) -> str | None:
        """Which edge Link must cross toward world point (x, y); None when inside."""
        (x0, y0), (w, h) = self.origin, self.size
        over = {"up": y0 - y, "down": y - (y0 + h - 1), "left": x0 - x, "right": x - (x0 + w - 1)}
        side, amount = max(over.items(), key=lambda kv: kv[1])
        return side if amount > 0 else None


def box_hits(x: int, y: int, boxes) -> bool:
    """True when Link's body at (x, y) overlaps any (x0, y0, x1, y1) box."""
    return any(bx0 <= x + 14 and x + 1 <= bx1 and by0 <= y + 22 and y + 9 <= by1
               for bx0, by0, bx1, by1 in boxes)


def blocking_box(at: tuple[int, int], toward: tuple[int, int]) -> tuple[int, int, int, int]:
    """A 16 px box just ahead of Link at `at`, moving toward `toward` (stall re-plan)."""
    x, y = at
    dx, dy = (toward[0] > x) - (toward[0] < x), (toward[1] > y) - (toward[1] < y)
    if dx > 0:
        return (x + 15, y + 9, x + 31, y + 22)
    if dx < 0:
        return (x - 16, y + 9, x, y + 22)
    if dy > 0:
        return (x + 1, y + 23, x + 14, y + 39)
    return (x + 1, y - 8, x + 14, y + 8)


def edge_box(bounds: tuple[int, int, int, int], side: str, at: tuple[int, int]) -> tuple[int, int, int, int]:
    """Box that closes the outermost two lattice rows (or columns) of `side` around
    Link's column (row) at `at`, leaving nodes 8 px further in open. Used when an edge
    push does not scroll, so route_to_edge picks another spot on that edge."""
    x0, y0, x1, y1 = bounds
    x, y = at
    if side == "up":
        return (x + 1, y0 - 64, x + 14, y0 + 14)
    if side == "down":
        return (x + 1, y1 + 17, x + 14, y1 + 64)
    if side == "left":
        return (x0 - 64, y + 9, x0 + 6, y + 22)
    return (x1 + 8, y + 9, x1 + 64, y + 22)


def dpad_toward(here: tuple[int, int], target: tuple[int, int], near: int = 6) -> tuple[str, int]:
    """("Up,Right"-style buttons, frames) for one short hold toward target; ("", 0) on arrival.

    Within 1 px per axis counts as there. Holds 4 frames while any axis is more than
    `near` px off, else 1 frame so Link (about 1-2 px/frame) does not overshoot.
    """
    dx, dy = target[0] - here[0], target[1] - here[1]
    buttons = [b for b, on in (("Up", dy < -1), ("Down", dy > 1), ("Left", dx < -1), ("Right", dx > 1)) if on]
    if not buttons:
        return "", 0
    return ",".join(buttons), 4 if max(abs(dx), abs(dy)) > near else 1


def octilinear(a: tuple[int, int], b: tuple[int, int], step: int = 2):
    """Points Link passes holding both D-pad axes from a to b: diagonal, then straight."""
    x, y = a
    yield x, y
    while (x, y) != tuple(b):
        x += max(-step, min(step, b[0] - x))
        y += max(-step, min(step, b[1] - y))
        yield x, y


class TileRouter:
    """BFS over a 4 px lattice; subclasses supply attr(px, py)."""

    walk_attrs = WALK_ATTRS

    def __init__(self, probes=CORNER_PROBES):
        self.probes = tuple(probes)
        self._fit_cache: dict = {}

    def attr(self, px: int, py: int) -> int:  # pragma: no cover - abstract
        raise NotImplementedError

    def fits(self, x: int, y: int, blocked=()) -> bool:
        if blocked and box_hits(x, y, blocked):
            return False
        key = (x, y)
        hit = self._fit_cache.get(key)
        if hit is None:
            hit = self._fit_cache[key] = all(self.attr(x + dx, y + dy) in self.walk_attrs
                                             for dx, dy in self.probes)
        return hit

    def _flood(self, start, bounds, blocked, goal=None):
        """BFS from `start` (snapped to 4 px). Returns (prev, dist, best, s, g).

        With a goal, stops when it is reached and tracks the Manhattan-closest node.
        When Link's own node does not fit (standing on a door or edge tile), seeds up
        to four fitting nodes within 12 px.
        """
        x0, y0, x1, y1 = bounds

        def ok(x, y):
            return self.fits(x, y, blocked)

        s = (start[0] // STEP * STEP, start[1] // STEP * STEP)
        g = None if goal is None else (goal[0] // STEP * STEP, goal[1] // STEP * STEP)
        prev: dict = {s: None}
        dist = {s: 0}
        q = collections.deque([s])
        best = s

        def closer(c):
            return abs(c[0] - g[0]) + abs(c[1] - g[1]) < abs(best[0] - g[0]) + abs(best[1] - g[1])

        while True:
            while q:
                c = q.popleft()
                if g is not None:
                    if closer(c):
                        best = c
                    if c == g:
                        best = c
                        break
                for dx, dy in ((STEP, 0), (-STEP, 0), (0, STEP), (0, -STEP)):
                    n = (c[0] + dx, c[1] + dy)
                    if n not in prev and x0 <= n[0] <= x1 and y0 <= n[1] <= y1 and ok(*n):
                        prev[n] = c
                        dist[n] = dist[c] + STEP
                        q.append(n)
            if len(prev) > 1 or best == g:
                break
            seeds = [(s[0] + dx, s[1] + dy)
                     for dx in range(-12, 13, STEP) for dy in range(-12, 13, STEP)
                     if (dx or dy) and x0 <= s[0] + dx <= x1 and y0 <= s[1] + dy <= y1
                     and ok(s[0] + dx, s[1] + dy)]
            if not seeds:
                break
            seeds.sort(key=lambda p: abs(p[0] - s[0]) + abs(p[1] - s[1]))
            for seed in seeds[:4]:
                prev[seed] = s
                dist[seed] = abs(seed[0] - s[0]) + abs(seed[1] - s[1])
                q.append(seed)
        return prev, dist, best, s, g

    @staticmethod
    def _waypoints(prev, target):
        """Path start..target, keeping turns and a point every 64 px of straight run."""
        path = []
        while target is not None:
            path.append(target)
            target = prev[target]
        path.reverse()
        out = [path[0]]
        for i in range(1, len(path) - 1):
            p = path[i]
            turn = not (path[i - 1][0] == p[0] == path[i + 1][0] or path[i - 1][1] == p[1] == path[i + 1][1])
            if turn or abs(p[0] - out[-1][0]) + abs(p[1] - out[-1][1]) >= 64:
                out.append(p)
        if len(path) > 1:
            out.append(path[-1])
        return out

    def route(self, start, goal, bounds, nearest: bool = True, blocked: tuple = (), log=print):
        """Axis-aligned waypoints from `start` toward `goal` inside `bounds` (world px).

        Unreachable goal: the Manhattan-closest reached node when `nearest`, else None.
        """
        prev, _dist, best, s, g = self._flood(start, bounds, blocked, goal)
        target = g if g in prev else (best if nearest else None)
        if g not in prev and log is not None:
            log(f"    [diag] route g={g} unreachable from s={s}; best={best} visited={len(prev)}")
        if target is None:
            return None
        return self._waypoints(prev, target)

    def route_to_edge(self, start, side, goal, bounds, blocked: tuple = ()):
        """Waypoints to the reachable node on `side` of `bounds` that minimizes
        path length plus Manhattan distance to the off-area `goal`. None if no node
        on that edge is reachable."""
        prev, dist, _best, _s, _g = self._flood(start, bounds, blocked)
        x0, y0, x1, y1 = bounds
        on_edge = {
            "up": lambda n: n[1] <= y0 + STEP,
            "down": lambda n: n[1] >= y1 - STEP,
            "left": lambda n: n[0] <= x0 + STEP,
            "right": lambda n: n[0] >= x1 - STEP,
        }[side]
        edge = [n for n in prev if on_edge(n)]
        if not edge:
            return None
        target = min(edge, key=lambda n: (dist[n] + abs(n[0] - goal[0]) + abs(n[1] - goal[1]), n))
        return self._waypoints(prev, target)

    def clear_line(self, a, b, blocked=()) -> bool:
        """True when Link fits at every 2 px of the octilinear walk from a to b."""
        return all(self.fits(x, y, blocked) for x, y in octilinear(a, b))

    def smooth(self, points, blocked=()):
        """Drop waypoints the walker can skip by holding two D-pad axes at once."""
        points = [tuple(p) for p in points]
        if len(points) <= 2:
            return points
        out, i = [points[0]], 0
        while i < len(points) - 1:
            j = i + 1
            while j + 1 < len(points) and self.clear_line(points[i], points[j + 1], blocked):
                j += 1
            out.append(points[j])
            i = j
        return out


class OverworldTiles(TileRouter):
    """Live overworld attributes: ROM Tile16/Tile8 tables over the WRAM map16 buffer."""

    def __init__(self, rom_bytes: bytes, buf: bytes, frame: AreaFrame, tables: TileTables,
                 area: int, probes=CORNER_PROBES):
        super().__init__(probes)
        if len(buf) != 0x2000:
            raise ValueError(f"map16 buffer must be 0x2000 bytes, got {len(buf):#x}")
        area &= 0xFF
        if area >= 0x40:
            raise NoRouteError(f"area ${area:02X}: only world 0 ($00-$3F) Map16 is decoded; "
                               "Eon Abyss and special areas read other tables (tile_type_fast.asm)")
        self.data = rom_bytes
        self.tables = tables
        self.area = area
        self.map16 = tables.map16
        self.tiles = tables.area_types.get(area, tables.types)
        self.swamp = area in SWAMP_AREAS
        self.frame = frame
        self.v0708, self.v070A, self.v070C, self.v070E = frame.v0708, frame.v070A, frame.v070C, frame.v070E
        self.buf = bytes(buf)

    @staticmethod
    def read_frame(read16) -> AreaFrame:
        return AreaFrame(read16(0x7E0708), read16(0x7E070A), read16(0x7E070C), read16(0x7E070E))

    @classmethod
    def from_reader(cls, rom_bytes: bytes, tables: TileTables, read16, read_block, probes=CORNER_PROBES):
        """read16(addr) -> int and read_block(addr, size) -> bytes from a live emulator."""
        return cls(rom_bytes, read_block(0x7E2000, 0x2000), cls.read_frame(read16), tables,
                   read16(0x7E008A) & 0xFF, probes)

    def attr(self, px: int, py: int) -> int:
        x8 = px >> 3
        off = ((((py - self.v0708) & self.v070A) << 3) | ((x8 - self.v070C) & self.v070E)) & 0x1FFF
        m = self.buf[off] | (self.buf[off + 1] << 8)
        o = self.map16 + ((m << 2) | ((py & 8) >> 2) | (x8 & 1)) * 2
        if o + 1 >= len(self.data):
            return 0x01
        tile8 = (self.data[o] | (self.data[o + 1] << 8)) & 0x1FF
        if self.swamp and tile8 == SWAMP_BOG_TILE8:
            return DEEP_WATER
        return self.data[self.tiles + tile8]
