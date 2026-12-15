#!/usr/bin/env python3
"""CPU-built dungeon collision maps (LakeSnes) and a multi-room 2x2 flood fill.

Why: z3ed's `dungeon-tile-types` replay uses the VANILLA tile-attribute tables. Oracle rooms load
expanded attributes (Underworld_LoadCustomTileTypes $0E942A -> WallSel_LoadTileAttr), so the replay
is wrong for many Oracle rooms (D8 $A6: 1708/4096 cells). This helper runs the cart's REAL
Underworld_LoadRoom + LoadCustomTileTypes + LoadAttributeTable and returns the maps the game builds
at $7F2000 (upper / BG1, Link with $EE=0) and $7F3000 (lower / BG2), for both crystal-peg states
($7EC172 = 0 and 1; LoadAttributeTable calls Underworld_FlipCrystalPegAttribute when non-zero).

Load state: zeroed WRAM = new file (no room flags, shutters/key doors closed), torch table empty.

Evidence class: CPU (LakeSnes, real cart code), NOT earned play. Not modelled: sprites, tags firing,
pushed blocks, NMI/PPU.

CLI:
  OOS_TEST_ROM=cart.sfc python3 Tests/cpu_room_map.py dump --rooms 53,43 --out DIR
  OOS_TEST_ROM=cart.sfc python3 Tests/cpu_room_map.py diff --rooms 53,43 --tt 'DIR/tt_{room}.json'
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

LABELS = {"LoadDefaultTileTypes": 0x0E97D9, "Underworld_LoadRoom": 0x01873A,
          "Underworld_LoadCustomTileTypes": 0x0E942A, "Underworld_LoadAttributeTable": 0x01B8BF}
for _i, _n in enumerate(["Sprite_CheckActive", "Sprite_PrepOamCoord", "Sprite_OAM_AllocateDeferToPlayer",
                         "OAM_AllocateFromRegionB", "Sprite_Get_16_bit_Coords", "Sprite_PlayerCantPassThrough",
                         "Sprite_CheckDamageFromPlayer", "Sprite_GetTileAttr"]):
    LABELS[_n] = 0xFE8000 + _i

UW_BEHAVIOR_TABLE_PC = 0x03D7D8      # $07:D7D8 TileDetection_Execute_underworld (256 words, Link handlers)
PEG_RAM = 0x7EC172

# Link classes, from the vanilla handler table (usdasm bank_07 $07D7D8) as patched in the cart.
# The tests check the cart's handler words: B0-BD point at TileBehavior_Nothing in Oracle (vanilla: Pit).
SOLID = {0x01, 0x02, 0x03, 0x04, 0x0B, 0x26, 0x43, 0x6C, 0x6D, 0x6E, 0x6F,
         0x27,                    # Oracle MinishPotRim (solid for normal Link)
         0x65,                    # Oracle Minish-only tile
         0x46, 0x57,              # plaque, bonk rocks
         0x58, 0x59, 0x5A, 0x5B, 0x5C, 0x5D, 0x63,   # chests
         0x67} | set(range(0xC0, 0xD0))              # raised peg, torches
SLOPE = set(range(0x10, 0x14)) | set(range(0x18, 0x1C))   # diagonal walls: treated solid (conservative)
DEEP_WATER = {0x08}
PIT = {0x20}
LEDGE = set(range(0x28, 0x30))
LIFT = set(range(0x50, 0x57))             # pots/bushes: passable after lifting
BLOCK = set(range(0x70, 0x80))            # pushable/replaceable blocks: not modelled as passable
DOOR = set(range(0x80, 0xB0))             # door attributes (open doorway tiles)
KEYDOOR = set(range(0xF0, 0x100))         # FlaggableDoor: locked until opened with a key
STAIRS = {0x1D, 0x1E, 0x1F, 0x22, 0x3D, 0x3E, 0x3F} | set(range(0x30, 0x38))


def classify(t: int) -> str:
    if t in SOLID:
        return "solid"
    if t in SLOPE:
        return "slope"
    if t in DEEP_WATER:
        return "water"
    if t in PIT:
        return "pit"
    if t in LEDGE:
        return "ledge"
    if t in LIFT:
        return "lift"
    if t in BLOCK:
        return "block"
    if t in KEYDOOR:
        return "keydoor"
    if t in DOOR:
        return "door"
    if t in STAIRS:
        return "stairs"
    return "floor"


def default_passable(*, swim=True, keys=True, lift=True) -> set[str]:
    s = {"floor", "door", "stairs"}
    if swim:
        s.add("water")
    if keys:
        s.add("keydoor")
    if lift:
        s.add("lift")
    return s


# ---------------------------------------------------------------------------------------------
# CPU map build
# ---------------------------------------------------------------------------------------------
def cart_paths():
    from test_fortress_tingle_and_split_arena import ROM_PATH, SYM_PATH
    return ROM_PATH, SYM_PATH


def lakesnes():
    import test_webs_and_lilypads as W
    return W, W.lakesnes_lib()


def behavior_table(rom: bytes) -> list[int]:
    p = UW_BEHAVIOR_TABLE_PC
    return [rom[p + 2 * t] | rom[p + 2 * t + 1] << 8 for t in range(256)]


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


# New-file init (bank_02 $02DAF9-$02DB27): 4x128 bytes of pushable-block data -> $7EF940 and
# 3x128 bytes of torch data -> $7EFB40, read through the cart's own LDA.l operands.
SPECIAL_OBJECT_COPIES = [(0x02DAF9 + 7 * i, 0x7EF940 + 0x80 * i) for i in range(4)] + \
                        [(0x02DB15 + 7 * i, 0x7EFB40 + 0x80 * i) for i in range(3)]


def load_special_objects(h, rom: bytes) -> None:
    for op_addr, dst in SPECIAL_OBJECT_COPIES:
        p = lorom_pc(op_addr)
        assert rom[p] == 0xBF, f"expected LDA.l long,X at ${op_addr:06X}"
        src = lorom_pc(rom[p + 1] | rom[p + 2] << 8 | rom[p + 3] << 16)
        for i in range(0x80):
            h.put(dst + i, rom[src + i])


def cpu_room_maps(lib, rom: bytes, room: int, W=None) -> dict[int, tuple[bytes, bytes]]:
    """Return {peg_state: (upper $7F2000, lower $7F3000)} built by the cart's own room loader."""
    if W is None:
        import test_webs_and_lilypads as W  # noqa: N806
    h = W.Harness(lib, rom, dict(LABELS))
    h.reset_ram()
    load_special_objects(h, rom)
    h.put16(0xA0, room)
    h.call("LoadDefaultTileTypes", long=True)
    h.call("Underworld_LoadRoom", long=True, limit=3_000_000)
    h.call("Underworld_LoadCustomTileTypes", long=True, limit=3_000_000)
    snap = bytes(h.ram)
    out = {}
    for peg in (0, 1):
        h.ram[:] = snap
        h.put(PEG_RAM, peg)
        h.call("Underworld_LoadAttributeTable", long=True, limit=3_000_000)
        b = 0x7F2000 - 0x7E0000
        out[peg] = (bytes(h.ram[b:b + 0x1000]), bytes(h.ram[b + 0x1000:b + 0x2000]))
    return out


def tt_maps(path: Path) -> tuple[bytes, bytes]:
    """z3ed dungeon-tile-types --layer both --format json -> (upper, lower) 4096-byte maps."""
    d = json.loads(Path(path).read_text())
    maps = []
    for layer in d["layers"]:
        rows = layer["rows"]
        maps.append(bytes(int(v, 16) for row in rows for v in row.split()))
    assert len(maps) == 2 and all(len(m) == 4096 for m in maps), path
    return maps[0], maps[1]


def diff_cells(a: bytes, b: bytes) -> list[tuple[int, int, int, int]]:
    return [(i & 63, i >> 6, a[i], b[i]) for i in range(4096) if a[i] != b[i]]


# ---------------------------------------------------------------------------------------------
# Multi-room flood fill (Link 2x2 footprint, screen-edge crossings, stairs)
# ---------------------------------------------------------------------------------------------
class World:
    """Footprint (room, c, r) covers cells c..c+1, r..r+1 of the upper map.

    Link's tile probes (bank_07): columns X, X+8, X+15 and rows Y+8, Y+16, Y+23 -> 2x2 cells when
    8px-aligned; a 1-cell step sweeps the union, so 4-neighbour footprint steps are exact for walls.
    Screen edges (bank_02 Underworld_TryScreenEdgeTransition / bank_07 edge check: Link y<4 or
    >=$1DC, x<8 or >=$1E9): N footprint row 1 <-> neighbour (room-$10) row 61; W col 0 <-> col 62.
    A footprint on the dungeon exit (types 8E/8F) never crosses an edge (it leaves the dungeon).
    """

    def __init__(self, maps: dict[int, bytes], passable: set[str] | None = None, overrides=None):
        self.maps = maps
        self.passable = passable or default_passable()
        self.overrides = overrides or {}   # {(room, c, r): class}
        self.links: dict[tuple, list[tuple]] = {}
        self.feather = 0   # max Feather hop length in cells (8px); 0 = no hops

    def cls(self, room, c, r) -> str:
        o = self.overrides.get((room, c, r))
        if o:
            return o
        return classify(self.maps[room][r * 64 + c])

    def ok(self, room, c, r) -> bool:
        """Standable: no blocking cell under the 2x2, and not all four cells pit.

        Pit rule (bank_07 TileDetect_BigArea $07CF12 + $07885F): Link falls only when all four
        corner probes (X/X+15, Y+8/Y+23) are pit ($59 & $0F == $0F); for an 8px-aligned footprint
        those are its four cells. So Link may overhang a pit with one column/row on floor.
        """
        if room not in self.maps or not (0 <= c < 63 and 0 <= r < 63):
            return False
        cl = [self.cls(room, c + dx, r + dy) for dx in (0, 1) for dy in (0, 1)]
        if all(k == "pit" for k in cl):
            return False
        return all(k in self.passable or k == "pit" for k in cl)

    def airborne_ok(self, room, c, r) -> bool:
        """A Feather hop passes over pits/water/floor but not walls."""
        if room not in self.maps or not (0 <= c < 63 and 0 <= r < 63):
            return False
        return all(self.cls(room, c + dx, r + dy) in self.passable | {"pit"} for dx in (0, 1) for dy in (0, 1))

    def is_exit(self, room, c, r) -> bool:
        m = self.maps[room]
        return any(m[(r + dy) * 64 + c + dx] in (0x8E, 0x8F) for dx in (0, 1) for dy in (0, 1))

    def link(self, a: tuple, b: tuple, both=True):
        self.links.setdefault(a, []).append(b)
        if both:
            self.links.setdefault(b, []).append(a)

    def edge_moves(self, p):
        room, c, r = p
        if self.is_exit(room, c, r):
            return
        if r == 1:
            yield (room - 0x10, c, 61)
        if r == 61:
            yield (room + 0x10, c, 1)
        if c == 0 and (room & 0x0F):
            yield (room - 1, 62, r)
        if c == 62 and (room & 0x0F) != 0x0F:
            yield (room + 1, 0, r)

    @staticmethod
    def lateral_in_band(c, r, dc, dr) -> bool:
        """Doorway rule: within 4 cells of a room edge Link only moves toward/away from that edge
        (a doorway, $6C, blocks sideways motion; the band beyond the wall line is not a hallway)."""
        nc, nr = c + dc, r + dr
        if dc and ((r <= 2 and nr <= 2) or (r >= 60 and nr >= 60)):
            return True
        if dr and ((c <= 2 and nc <= 2) or (c >= 60 and nc >= 60)):
            return True
        return False

    def closed_seams(self, room) -> dict[str, bool]:
        """Quadrant seams closed by walls on both sides (rows 27-29 and 36-38 / cols 27-29 and 36-38
        mostly solid). The floor between them is not a hallway: Link crosses it only through a door
        transition, so it is treated like the edge band (no sideways motion)."""
        cache = self.__dict__.setdefault("_seams", {})
        if room not in cache:
            m = self.maps[room]

            def solid(c, r):
                return classify(m[r * 64 + c]) in ("solid", "slope")

            def wall_rows(rows, cols):
                return sum(1 for c in cols if any(solid(c, r) for r in rows)) >= 20

            def wall_cols(cols, rows):
                return sum(1 for r in rows if any(solid(c, r) for c in cols)) >= 20

            def bare(c, r):                # plain floor 00: the margin between quadrant walls
                return m[r * 64 + c] == 0x00

            def open_rows(rows, cols):     # the seam centre itself is (almost) all bare floor
                return sum(1 for c in cols for r in rows if bare(c, r)) >= 0.9 * len(rows) * len(cols)

            left, right, top, bottom = range(0, 32), range(32, 64), range(0, 32), range(32, 64)
            mid = (31, 32)
            cache[room] = {
                "h_left": wall_rows((27, 28, 29), left) and wall_rows((36, 37, 38), left)
                and open_rows(mid, left),
                "h_right": wall_rows((27, 28, 29), right) and wall_rows((36, 37, 38), right)
                and open_rows(mid, right),
                "v_top": wall_cols((27, 28, 29), top) and wall_cols((36, 37, 38), top)
                and sum(1 for r in top for c in mid if bare(c, r)) >= 0.9 * 64,
                "v_bottom": wall_cols((27, 28, 29), bottom) and wall_cols((36, 37, 38), bottom)
                and sum(1 for r in bottom for c in mid if bare(c, r)) >= 0.9 * 64,
            }
        return cache[room]

    def lateral_in_seam(self, room, c, r, dc, dr) -> bool:
        seams = self.closed_seams(room)
        if dc and 30 <= r <= 34:
            return seams["h_left" if c < 31 else "h_right"]
        if dr and 30 <= c <= 34:
            return seams["v_top" if r < 31 else "v_bottom"]
        return False

    def neighbours(self, p):
        room, c, r = p
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            q = (room, c + dc, r + dr)
            if (self.ok(*q) and not self.lateral_in_band(c, r, dc, dr)
                    and not self.lateral_in_seam(room, c, r, dc, dr)):
                yield q
        for q in self.edge_moves(p):
            if self.ok(*q):
                yield q
        yield from (q for q in self.links.get(p, ()) if self.ok(*q))
        if self.feather:
            # Feather hop: up to `feather` cells (8px each) of straight travel over pits; every
            # intermediate footprint must be wall-free (airborne_ok), the landing standable.
            for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                for k in range(2, self.feather + 1):
                    mid = (room, c + dc * (k - 1), r + dr * (k - 1))
                    if not self.airborne_ok(*mid):
                        break
                    q = (room, c + dc * k, r + dr * k)
                    if self.ok(*q) and not self.ok(*mid):
                        yield q

    def flood(self, starts) -> dict[tuple, tuple]:
        seen = {}
        dq = deque()
        for s in starts:
            if self.ok(*s):
                seen[s] = None
                dq.append(s)
        while dq:
            p = dq.popleft()
            for q in self.neighbours(p):
                if q not in seen:
                    seen[q] = p
                    dq.append(q)
        return seen

    @staticmethod
    def path(seen, goal):
        out = []
        while goal is not None:
            out.append(goal)
            goal = seen[goal]
        return out[::-1]

    @staticmethod
    def hops(seen, goal) -> list[str]:
        """Room changes / stair links along the BFS path, as 'RR(c,r)->RR(c,r)'."""
        out, prev = [], None
        for q in World.path(seen, goal):
            if prev is not None and (q[0] != prev[0] or abs(q[1] - prev[1]) + abs(q[2] - prev[2]) > 1):
                out.append(f"{prev[0]:02X}({prev[1]},{prev[2]})->{q[0]:02X}({q[1]},{q[2]})")
            prev = q
        return out

    def touching(self, room, cells) -> list[tuple]:
        """Footprints in `room` that overlap any of `cells` [(c, r)]."""
        res = set()
        for c, r in cells:
            for dc in (0, -1):
                for dr in (0, -1):
                    if self.ok(room, c + dc, r + dr):
                        res.add((room, c + dc, r + dr))
        return sorted(res)


class CpuWorld(World):
    """World + z3ed describe-room data: doors, spiral stairs, crystal-peg switches.

    Doors: F0-FF cells within a door's box take the door's kind (shutter / keydoor / bkdoor); they
    are passable only when that kind is in `passable` or the door 'RR@x,y' is in `opened`.
    Spiral stairs (describe staircases): cells (x+1..x+2, y..y+3) are the stair body (blocked);
    footprint (x+1, y+4) in front of it links to the destination stair's front footprint
    (pairs by equal tile coords when the destination has several stairs back).
    """

    def __init__(self, maps, passable=None):
        super().__init__(maps, passable)
        self.doors: dict[tuple, str] = {}
        self.opened: set[str] = set()
        self.stair_front: dict[tuple, tuple] = {}

    def cls(self, room, c, r) -> str:
        d = self.doors.get((room, c, r))
        if d:
            kind, name = d
            return "floor" if (kind in self.passable or name in self.opened) else "solid"
        return super().cls(room, c, r)

    def add_doors(self, desc: dict[int, dict]) -> None:
        for room, d in desc.items():
            m = self.maps[room]
            for door in d.get("doors", []):
                x, y, t = door["tile_x"], door["tile_y"], door["type"]
                kind = ("bkdoor" if "Big Key" in t else "keydoor" if "Small Key" in t
                        else "shutter" if "Shutter" in t else "door")
                name = f"{room:02X}@{x},{y}"
                for yy in range(max(0, y - 4), min(64, y + 5)):
                    for xx in range(max(0, x - 1), min(64, x + 5)):
                        if m[yy * 64 + xx] >= 0xF0:
                            self.doors[(room, xx, yy)] = (kind, name)
                if kind != "door":
                    # The closed leaf draws wall tiles too; opening redraws the whole doorway
                    # (bounds 32x24 px for N/S, 24x32 for W/E): its two middle lines become passable.
                    vertical = door.get("direction") in ("North", "South")
                    b = door.get("bounds_px") or {"x": x * 8, "y": y * 8, "width": 32 if vertical else 24,
                                                  "height": 24 if vertical else 32}
                    bx, by = b["x"] // 8, b["y"] // 8
                    bw, bh = b["width"] // 8, b["height"] // 8
                    cells = ([(bx + 1, yy) for yy in range(by, by + bh)] + [(bx + 2, yy) for yy in range(by, by + bh)]
                             if vertical else
                             [(xx, by + 1) for xx in range(bx, bx + bw)] + [(xx, by + 2) for xx in range(bx, bx + bw)])
                    for xx, yy in cells:
                        if 0 <= xx < 64 and 0 <= yy < 64:
                            self.doors[(room, xx, yy)] = (kind, name)

    def add_stairs(self, desc: dict[int, dict]) -> None:
        stairs = {room: d.get("staircases", []) for room, d in desc.items()}
        for room, lst in stairs.items():
            for s in lst:
                x, y = s["tile_x"], s["tile_y"]
                for xx in (x + 1, x + 2):
                    for yy in range(y, y + 4):
                        self.overrides[(room, xx, yy)] = "stair"
                self.stair_front[(room, x, y)] = (room, x + 1, y + 4)
        for room, lst in stairs.items():
            for s in lst:
                dst = int(s.get("destination_room") or "0xFFFF", 16)
                if dst not in stairs:
                    continue
                back = [b for b in stairs[dst] if int(b.get("destination_room") or "0xFFFF", 16) == room]
                same = [b for b in back if (b["tile_x"], b["tile_y"]) == (s["tile_x"], s["tile_y"])]
                for b in same or back:
                    self.link(self.stair_front[(room, s["tile_x"], s["tile_y"])],
                              self.stair_front[(dst, b["tile_x"], b["tile_y"])], both=False)


PROJECTILE_BLOCK = {"solid", "slope", "block", "keydoor", "shutter", "bkdoor", "stair"}


def switch_cells(desc: dict[int, dict]) -> dict[int, list[tuple[int, int]]]:
    """PegSwitch sprites (id 0x1E, z3ed 'PegSwitch') -> top-left tile8 cell of their 16x16 box."""
    out = {}
    for room, d in desc.items():
        for s in d.get("sprites", []):
            if int(s["sprite_id"], 16) == 0x1E:
                out.setdefault(room, []).append((2 * s["x"], 2 * s["y"]))
    return out


def can_hit(world: World, p, sw, mode: str) -> bool:
    """Can Link at footprint p hit the switch whose 2x2 box starts at sw (same room)?

    melee: aligned (boxes overlap on one axis) with a gap <= 2 cells. CPU-measured on C4 (real
      Link_Main + Sprite_Main, PegSwitch 0x1E at (400,336)): sword L2 ($7EF359=2) hits from Link
      x=432 (16 px gap) THROUGH two raised-peg cells; sword L1 does not. Tiles are not checked.
    ranged: aligned and every cell between is not PROJECTILE_BLOCK; raised pegs (67) do not block
      (CPU: the L2 full-HP sword beam hits the C4 switch from x=464 across the raised pegs).
    """
    room, c, r = p
    sx, sy = sw
    ov_x = c <= sx + 1 and sx <= c + 1
    ov_y = r <= sy + 1 and sy <= r + 1
    if not (ov_x or ov_y):
        return False
    if ov_x and ov_y:
        return True
    if ov_x:
        lo, hi = (r + 2, sy - 1) if sy > r else (sy + 2, r - 1)
        between = [(cc, rr) for rr in range(lo, hi + 1) for cc in (max(c, sx), min(c + 1, sx + 1))]
    else:
        lo, hi = (c + 2, sx - 1) if sx > c else (sx + 2, c - 1)
        between = [(cc, rr) for cc in range(lo, hi + 1) for rr in (max(r, sy), min(r + 1, sy + 1))]
    gap = hi - lo + 1
    if mode == "melee":
        return gap <= 2
    m = world.maps[room]
    return all(m[rr * 64 + cc] == 0x67 or world.cls(room, cc, rr) not in PROJECTILE_BLOCK
               for cc, rr in between)


def peg_flood(worlds: dict[int, World], switches, starts, mode: str = "melee", start_peg: int = 0):
    """BFS over (footprint, peg). worlds[peg] holds the maps built with $7EC172 = peg. The peg state
    is global (one WRAM byte), so a switch hit in any room flips it for every room."""
    seen = {}
    dq = deque()
    for s in starts:
        st = (s, start_peg)
        if worlds[start_peg].ok(*s):
            seen[st] = None
            dq.append(st)
    while dq:
        p, peg = dq.popleft()
        w = worlds[peg]
        nxt = [(q, peg) for q in w.neighbours(p)]
        if mode != "none" and any(can_hit(w, p, sw, mode) for sw in switches.get(p[0], ())):
            if worlds[1 - peg].ok(*p):
                nxt.append((p, 1 - peg))
        for st in nxt:
            if st not in seen:
                seen[st] = (p, peg)
                dq.append(st)
    return seen


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["dump", "diff"])
    ap.add_argument("--rooms", required=True, help="comma list of hex room ids")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--tt", help="z3ed tile-types json path pattern with {room} (2 hex digits upper)")
    a = ap.parse_args(argv)
    rom_path, _ = cart_paths()
    rom = rom_path.read_bytes()
    W, lib = lakesnes()
    if lib is None:
        print("LakeSnes CPU library unavailable", file=sys.stderr)
        return 2
    for tok in a.rooms.split(","):
        room = int(tok, 16)
        maps = cpu_room_maps(lib, rom, room, W)
        if a.cmd == "dump":
            a.out.mkdir(parents=True, exist_ok=True)
            for peg, (up, lo) in maps.items():
                (a.out / f"cpu_{room:02X}_peg{peg}_upper.bin").write_bytes(up)
                (a.out / f"cpu_{room:02X}_peg{peg}_lower.bin").write_bytes(lo)
            print(f"{room:02X} dumped")
        else:
            up, lo = tt_maps(Path(a.tt.format(room=f"{room:02X}")))
            du, dl = diff_cells(maps[0][0], up), diff_cells(maps[0][1], lo)
            print(f"{room:02X} upper {len(du)} lower {len(dl)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
