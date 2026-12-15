"""D8 play risks R1/R2/R5 on game-built collision maps (CPU harness, NOT earned play).

Evidence class: CPU (LakeSnes). The collision map of each room is built by the REAL
Underworld_LoadRoom + Underworld_LoadCustomTileTypes ($0E942A, Oracle WallSel_LoadTileAttr)
+ Underworld_LoadAttributeTable on the cart under test. z3ed's tile-type replay
(dungeon-tile-types, "custom_tile_types": "vanilla") is NOT used as truth.

  python3 Tests/test_d8_risks_cpu.py --dump OUTDIR [--tt TTDIR]   # write maps (+ diff vs z3ed tt json)

OOS_TEST_ROM / OOS_TEST_SYM name the compiled cart and symbols.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_webs_and_lilypads as W  # noqa: E402
from test_fortress_tingle_and_split_arena import CompiledHarness, ROM_PATH, SYM_PATH, load_symbols  # noqa: E402

D8_ROOMS = (0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0xA0, 0xA6, 0xB0, 0x96)
PLATE_TYPES = {0x23, 0x24, 0x25, 0x3B}          # D8Farore_ProbeSpriteOnPlate (farore_d8_follow.asm:689-692)
FARORE_FOOT_OK = {0x00} | PLATE_TYPES            # D8Farore_CheckFootprint allow-list (farore_d8_companion.asm)
LABELS = {"LoadDefaultTileTypes": 0x0E97D9, "Underworld_LoadRoom": 0x01873A,
          "Underworld_LoadCustomTileTypes": 0x0E942A, "Underworld_LoadAttributeTable": 0x01B8BF}
for _i, _n in enumerate(["Sprite_CheckActive", "Sprite_PrepOamCoord", "Sprite_OAM_AllocateDeferToPlayer",
                         "OAM_AllocateFromRegionB", "Sprite_Get_16_bit_Coords", "Sprite_PlayerCantPassThrough",
                         "Sprite_CheckDamageFromPlayer", "Sprite_GetTileAttr"]):
    LABELS[_n] = 0xFE8000 + _i


def real_room_state(lib, rom, room, prev_room=None, entry=None):
    """Run the real room build; return (harness RAM copy, upper map, lower map).

    entry="file_load": fresh RAM, LoadDefaultTileTypes ($0E97D9, which the game runs only in
    Module05_LoadFile $02:8160), then the room. That is the state of the first room after a file
    load / Continue. entry="transition" (default when prev_room is given): build prev_room that
    way first, then this room without LoadDefaultTileTypes, as the interroom ($02:8A5B) and stair
    ($02:8CE5/$02:9407) paths do. The room build reads the tile-type table the previous load left
    (the door-frame original word differs), so the two entries can give different door-lane cells.
    """
    if entry is None:
        entry = "transition" if prev_room is not None else "file_load"
    h = W.Harness(lib, rom, dict(LABELS))
    h.reset_ram()
    for i in range(0x120):
        h.put(0x7EFB40 + i, 0xFF)            # torch table terminator the game has in SRAM
    h.put(0x7EF3CA, 0x00)                    # SavedWorld: Sky $87 is special-world, kept $00
    rooms = [prev_room, room] if entry == "transition" else [room]
    for n, rm in enumerate(rooms):
        if n:
            h.put16(0xA2, rooms[n - 1])          # previous room: the shutter Link came through starts open
        elif prev_room is not None and entry == "file_load":
            h.put16(0xA2, prev_room)
        h.put16(0xA0, rm)
        h.put16(0x048E, rm)
        if n == 0:
            h.call("LoadDefaultTileTypes", long=True)
        h.call("Underworld_LoadRoom", long=True, limit=3_000_000)
        h.call("Underworld_LoadCustomTileTypes", long=True, limit=3_000_000)
        h.call("Underworld_LoadAttributeTable", long=True, limit=3_000_000)
    b = 0x7F2000 - 0x7E0000
    return bytes(h.ram), bytes(h.ram[b:b + 0x1000]), bytes(h.ram[b + 0x1000:b + 0x2000])


def tt_layers(path):
    d = json.loads(Path(path).read_text())
    out = {}
    for layer in d["layers"]:
        out[layer["layer"]] = bytes(int(v, 16) for row in layer["rows"] for v in row.split())
    return out


def dump(outdir, ttdir=None):
    lib = W.lakesnes_lib()
    rom = ROM_PATH.read_bytes()
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    summary = []
    for room in D8_ROOMS:
        _, up, lo = real_room_state(lib, rom, room)
        rec = {"room": f"0x{room:02X}",
               "upper_rows": [" ".join(f"{v:02X}" for v in up[r * 64:(r + 1) * 64]) for r in range(64)],
               "lower_rows": [" ".join(f"{v:02X}" for v in lo[r * 64:(r + 1) * 64]) for r in range(64)]}
        plates = {name: [(i % 64, i // 64, m[i]) for i in range(4096) if m[i] in PLATE_TYPES]
                  for name, m in (("upper", up), ("lower", lo))}
        rec["plates"] = plates
        row = {"room": f"0x{room:02X}", "cpu_plates_upper": len(plates["upper"]),
               "cpu_plates_lower": len(plates["lower"])}
        if ttdir:
            tt = tt_layers(Path(ttdir) / f"tt_0x{room:02X}.json")
            for name, m in (("upper", up), ("lower", lo)):
                diff = [i for i in range(4096) if m[i] != tt[name][i]]
                row[f"diff_{name}"] = len(diff)
                row[f"tt_plates_{name}"] = sum(1 for v in tt[name] if v in PLATE_TYPES)
                pairs = {}
                for i in diff:
                    k = f"{tt[name][i]:02X}->{m[i]:02X}"
                    pairs[k] = pairs.get(k, 0) + 1
                row[f"top_{name}"] = sorted(pairs.items(), key=lambda kv: -kv[1])[:6]
        (outdir / f"cpu_0x{room:02X}.json").write_text(json.dumps(rec, indent=1))
        summary.append(row)
        print(json.dumps(row))
    (outdir / "summary.json").write_text(json.dumps(summary, indent=1))


LINK_MAIN = 0x078000
SPRITE_MAIN = 0x068328
UNDERWORLD_RESET_SPRITES = 0x09C114
HANDLE_ROOM_TAGS = 0x01C2FD                     # Underworld_HandleRoomTags (RTL)
PROCESS_DOORS = 0x01CE70                        # Underworld_ProcessTorchesAndDoors (key/big-key door contact, RTL)
OPERATE_SHUTTERS = 0x01D38F                     # OperateShutterDoors (Module07_05, RTL)
MODULE07_02_0F = 0x028BAE                       # end of inter-room transition: closes the shutter Link came through (RTS)
FRAME_STEPS = 400_000
SPRITE_FARORE, FARORE_SUB = 0x73, 0xD8
HOLD_ACTIVE, HOLD_ROOM = 0x7F5F92, 0x7F5F95     # Core/symbols.asm D8Farore_HoldActive / HoldRoomLo
SOLID = {1, 2, 3, 4, 0x0B, 0x26, 0x27}
PIT = {0x20} | set(range(0xB0, 0xBE))


def probe_cells(x, y):
    """Cells Link's tile detection reads at top-left (x, y): cols X/X+8/X+15, rows Y+8/+16/+23."""
    cols = {((x + o) >> 3) & 0x3F for o in (0, 8, 15)}
    rows = {((y + o) >> 3) & 0x3F for o in (8, 16, 23)}
    return [(c, r) for r in sorted(rows) for c in sorted(cols)]


class D8Room:
    """One room session: full RAM after the real room build, real sprite load, real per-frame code."""

    def __init__(self, test, lib, wlib, rom, symbols, room, prev_room, link_xy, face=0, entry=None):
        ram, self.l0, self.l1 = real_room_state(wlib, rom, room, prev_room=prev_room, entry=entry)
        self.room = room
        self.base_x, self.base_y = (room & 0x0F) * 0x200, (room >> 4) * 0x200
        self.c = c = CompiledHarness(lib, rom, symbols, default_db=0)
        test.addCleanup(c.close)
        self.lib = lib
        c.ram[:] = ram
        c.put16(0xA0, room)
        c.put16(0x048E, room)
        c.put16(0xA2, prev_room)
        c.put(0x1B, 1)
        c.put(0x10, 0x07)
        c.put(0x11, 0x00)
        c.put(0xEE, 0)
        c.put(0x040C, 0x04)            # D8 dungeon index D8Farore_Presence requires
        c.put16(0xEC, 0x01F8)          # tile-detect coordinate mask Underworld_LoadEntrance sets
        c.put(0x2F, face * 2)
        self.set_link(*link_xy)
        self.camera()
        self.call_long(UNDERWORLD_RESET_SPRITES, 200_000)

    # -- execution ---------------------------------------------------------
    def _run(self, limit, stop):
        c, cpu = self.c, self.c.cpu
        for _ in range(limit):
            if stop(cpu):
                return
            self.lib.cpu_runOpcode(c.p)
        raise TimeoutError(f"did not return in {limit} opcodes (PC ${cpu.k:02X}:{cpu.pc:04X})")

    def _prime(self, addr):
        cpu = self.c.cpu
        cpu.mf = cpu.xf = True
        cpu.a = cpu.x = cpu.y = 0
        cpu.db = cpu.dp = 0
        cpu.k, cpu.pc = addr >> 16, addr & 0xFFFF

    def call_long(self, addr, limit=FRAME_STEPS):
        self._prime(addr)
        self.c.ram[0x01FD:0x0200] = bytes([0xFD, 0xFF, 0x00])   # RTL to $00:FFFE
        self.c.cpu.sp = 0x01FC
        self._run(limit, lambda cpu: cpu.k == 0 and cpu.pc == 0xFFFE)

    def call_short(self, addr, limit=FRAME_STEPS):
        self._prime(addr)
        self.c.ram[0x01FE:0x0200] = bytes([0xFF, 0x6F])         # RTS to bank:7000
        self.c.cpu.sp = 0x01FD
        k = addr >> 16
        self._run(limit, lambda cpu: cpu.k == k and cpu.pc == 0x7000)

    def camera(self):
        x, y = self.link()
        self.c.put16(0xE2, self.base_x + (0x100 if x >= 0x100 else 0))
        self.c.put16(0xE8, self.base_y + (0x100 if y >= 0x100 else 0))

    def frame(self, pad=0, newpad=0):
        """One gameplay frame in Module07 order: shutters if $11=5, else Link, tags, doors, sprites."""
        c = self.c
        c.put(0x1A, (c.get(0x1A) + 1) & 0xFF)
        c.put(0xF0, pad)
        c.put(0xF2, 0)
        c.put(0xF4, 0)
        c.put(0xF6, newpad)
        if c.get(0x11) == 0x05:
            self.call_long(OPERATE_SHUTTERS)
            return
        self.call_long(LINK_MAIN)
        if c.get(0x11) == 0:
            self.call_long(HANDLE_ROOM_TAGS)
        if c.get(0x11) == 0:
            self.call_long(PROCESS_DOORS)
        self.call_long(SPRITE_MAIN)

    # -- state -------------------------------------------------------------
    def set_link(self, x, y):
        self.c.put16(0x22, self.base_x + x)
        self.c.put16(0x20, self.base_y + y)

    def link(self):
        return self.c.get16(0x22) - self.base_x, self.c.get16(0x20) - self.base_y

    def farore_slot(self):
        c = self.c
        for s in range(16):
            if c.get(0x0DD0 + s) and c.get(0x0E20 + s) == SPRITE_FARORE and c.get(0x0E30 + s) == FARORE_SUB:
                return s
        return None

    def farore(self):
        c, s = self.c, self.farore_slot()
        return ((c.get(0x0D30 + s) << 8 | c.get(0x0D10 + s)) - self.base_x,
                (c.get(0x0D20 + s) << 8 | c.get(0x0D00 + s)) - self.base_y)

    def farore_placed(self):
        s = self.farore_slot()
        return s is not None and self.c.get(0x0DD0 + s) == 0x09 and self.c.get(0x0DB0 + s) != 0   # SprMiscB

    def holding(self):
        return self.c.get(HOLD_ACTIVE) != 0 and self.c.get(HOLD_ROOM) == (self.room & 0xFF)

    def door_mask(self):
        return self.c.get16(0x068C)

    def cell(self, x, y):
        return self.c.get(0x7F2000 + y * 64 + x)



def plate_groups(m):
    """Connected groups of plate cells (one 16x16 plate = 4 cells)."""
    cells = {(i % 64, i // 64) for i in range(4096) if m[i] in PLATE_TYPES}
    groups = []
    while cells:
        stack, g = [cells.pop()], []
        while stack:
            x, y = stack.pop()
            g.append((x, y))
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n in cells:
                    cells.remove(n)
                    stack.append(n)
        groups.append(sorted(g))
    return sorted(groups)


def plate_stand(cell):
    """Farore top-left for a plate whose top-left cell is `cell`: her probe (X+8, Y+14) and her
    footbox (X+0..15, Y+4..19) stay on the 2x2 plate. Link stands 24px north, facing up, so the
    first D8Farore_JoinBehind candidate (24px behind) is the plate."""
    cx, cy = cell
    fx, fy = cx * 8, cy * 8 - 4
    return (fx, fy), (fx, fy - 24)


# Plates (top-left cell) and shutters on the game-built maps; door index from $1980.
PLATES = {0x91: [(40, 53), (52, 53)], 0xA0: [(16, 52), (41, 20), (46, 45)]}
SHUTTER = {0x91: {"index": 3, "cells": [(x, y) for x in range(59, 64) for y in (48, 49)],
                  "walk_from": (424, 376), "pad": 0x01},
           0xA0: {"index": 1, "cells": [(x, y) for x in (47, 48) for y in (59, 60)],
                  "walk_from": (376, 420), "pad": 0x04}}
DOOR_BIT = [0x8000 >> i for i in range(16)]       # DungeonMask ($00:98C0)
# Spiral stair objects (0x138 up / 0x139 down) at tile (x, y); the matching stair in the other room
# shares the tile, so Link lands at the foot of the same column.
STAIRS = [(0x92, 50, 36, 0x93), (0x93, 50, 36, 0x92), (0x95, 8, 4, 0xA0), (0xA0, 8, 4, 0x95),
          (0xA0, 46, 4, 0xA6), (0xA6, 46, 4, 0xA0)]


class D8RiskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.wlib = W.lakesnes_lib()
        cls.rom = ROM_PATH.read_bytes()
        cls.symbols = load_symbols(SYM_PATH)

    def room(self, room, prev, link_xy, face=0, entry=None):
        return D8Room(self, self.lib, self.wlib, self.rom, self.symbols, room, prev, link_xy, face, entry)

    def walk(self, r, pad, frames):
        """Hold `pad`; stop when a transition module starts. Returns (link xy, $11)."""
        for _ in range(frames):
            r.frame(pad)
            if r.c.get(0x11) not in (0, 5):
                break
        return r.link(), r.c.get(0x11)

    def latch(self, r, stand):
        for _ in range(4):
            r.frame()
        self.assertTrue(r.farore_placed(), "real D8Farore_JoinBehind placed Farore")
        self.assertEqual(r.farore(), stand, "Farore stands on the plate cell")
        r.frame(newpad=0x80)                       # [A] beside Farore (D8Farore_Follow manual latch)
        self.assertTrue(r.holding(), "Farore latched Hold-on-Plate")
        for _ in range(40):                        # tag $24 -> $11=5 -> OperateShutterDoors runs out
            r.frame()
            if r.c.get(0x11) == 0 and r.c.get16(0x0690) == 0x10:
                break

    @staticmethod
    def shutter_index(r):
        return next(i for i in range(8) if r.c.get(0x1980 + i * 2) & 0xFE == 0x18)

    def shutter_open(self, r, room):
        sh = SHUTTER[room]
        bit = bool(r.door_mask() & DOOR_BIT[self.shutter_index(r)])
        cells = {r.cell(x, y) for x, y in sh["cells"]}
        return bit, cells

    # ---- ground truth -------------------------------------------------------
    def test_plate_groups_on_game_built_maps(self):
        for room, plates in PLATES.items():
            _, up, lo = real_room_state(self.wlib, self.rom, room)
            groups = plate_groups(up)
            self.assertEqual([g[0] for g in groups], sorted(plates), f"${room:02X} plate positions")
            self.assertTrue(all(len(g) == 4 for g in groups), f"${room:02X} plates are 2x2")
            self.assertEqual(plate_groups(lo), [], f"${room:02X} lower layer has no plates")

    def test_tag24_rooms_and_shutter_door_index(self):
        for room, sh in SHUTTER.items():
            ram, _, _ = real_room_state(self.wlib, self.rom, room)
            self.assertEqual(ram[0xAE], 0x24, f"${room:02X} tag1 = $24")
            self.assertEqual(ram[0x1980 + sh["index"] * 2] & 0xFE, 0x18, f"${room:02X} shutter door slot")

    # ---- R2: Farore on each plate opens the room's shutter ------------------
    def test_a0_each_plate_opens_s_shutter(self):
        for cell in PLATES[0xA0]:
            with self.subTest(plate=cell):
                stand, link = plate_stand(cell)
                r = self.room(0xA0, 0x95, link)
                self.assertEqual(self.shutter_open(r, 0xA0), (False, {0xF1}), "S shutter closed on load")
                self.latch(r, stand)
                bit, cells = self.shutter_open(r, 0xA0)
                self.assertTrue(bit, "door 1 flagged open")
                self.assertFalse(any(v >= 0xF0 or v in SOLID for v in cells), f"S door cells open: {cells}")
                self.assertTrue(r.holding(), "Farore holds")

    def test_door_lane_cells_clear_on_both_entries(self):
        """EstateDoor_RestoreTerrain defers EstateDoor_ClearSolidLip until after
        Underworld_LoadCustomTileTypes ($0E942A), so door-frame lane cells resolve to floor
        ($00) on BOTH transition entry AND file-load (Continue / first room after LoadFile)."""
        lanes = {0x90: ((47, 26), (48, 26)), 0x92: ((47, 26), (48, 26)),
                 0xA0: ((47, 26), (48, 26), (47, 58), (48, 58)), 0xA6: ((47, 26), (48, 26), (15, 39), (16, 39))}
        prev = {0x90: 0x91, 0x92: 0x91, 0xA0: 0x95, 0xA6: 0xA0}
        for room, cells in lanes.items():
            with self.subTest(room=f"{room:02X}"):
                _, tr, _ = real_room_state(self.wlib, self.rom, room, prev[room], entry="transition")
                _, fl, _ = real_room_state(self.wlib, self.rom, room, prev[room], entry="file_load")
                self.assertEqual({tr[y * 64 + x] for x, y in cells}, {0x00}, "transition entry: floor")
                self.assertEqual({fl[y * 64 + x] for x, y in cells}, {0x00}, "file-load entry: floor")

    def test_explicit_door_frame_cells_below_90_keep_custom_value(self):
        """Negative control: rooms < $90 with DoorFrame_ExplicitCells keep their custom value in
        both entries ($0E, $28: door_surround_overrides.asm DoorFrame_ExplicitRoom)."""
        cases = {0x0E: (0x1E, {0x12C: 2, 0x12D: 2, 0x132: 2, 0x133: 2, 0x1AC: 2, 0x1B3: 2}),
                 0x28: (0x38, {0x15D: 2, 0x162: 2, 0x19D: 0, 0x1A2: 0, 0x8DD: 2, 0x922: 0})}
        for room, (prev, want) in cases.items():
            for entry in ("transition", "file_load"):
                with self.subTest(room=f"{room:02X}", entry=entry):
                    _, up, _ = real_room_state(self.wlib, self.rom, room, prev, entry=entry)
                    self.assertEqual({c: up[c] for c in want}, want)

    def test_upper_quadrant_after_file_load_row26_allows_descent(self):
        """File-load entry (first room after Module05_LoadFile / Continue): walking down from the
        upper quadrant passes row 26 and enters the N-door transition in $90/$A0, passes row 26
        in $92 (stopped by closed MirrorLight N8 shutter until opened), and passes row 26 in $A6
        (stopped by locked Small Key Door N8 until Link holds a small key)."""
        for room, prev in ((0x90, 0x91), (0xA0, 0x95)):
            with self.subTest(room=f"{room:02X}"):
                r = self.room(room, prev, (376, 170), entry="file_load")
                r.c.put(0xA9, 1)
                r.c.put(0xAA, 0)
                (x, y), mod = self.walk(r, 0x04, 50)
                self.assertNotEqual(mod, 0, f"${room:02X} file_load: Link enters N-door transition, at ({x},{y})")
        with self.subTest(room="A6"):
            r = self.room(0xA6, 0xA0, (376, 170), entry="file_load")
            r.c.put(0xA9, 1)
            r.c.put(0xAA, 0)
            r.c.put(0x7EF36F, 0)
            (x, y), mod = self.walk(r, 0x04, 50)
            self.assertEqual(mod, 0, f"$A6 file_load keyless: locked N8 small-key door blocks Link, at ({x},{y})")
            self.assertGreater(y, 184, f"$A6 file_load: Link passed row 26 before locked N8 door, y={y}")
            r.c.put(0x7EF36F, 1)
            (x2, y2), mod2 = self.walk(r, 0x04, 50)
            self.assertEqual(mod2, 0x04, f"$A6 file_load with key: N8 unlocks ($11=0x04), at ({x2},{y2}) mod={mod2}")
        with self.subTest(room="92"):
            r = self.room(0x92, 0x91, (376, 170), entry="file_load")
            r.c.put(0xA9, 1)
            r.c.put(0xAA, 0)
            (x, y), mod = self.walk(r, 0x04, 50)
            self.assertEqual(mod, 0, f"$92 file_load unsolved: closed N8 shutter blocks Link, at ({x},{y})")
            self.assertGreater(y, 184, f"$92 file_load: Link passed row 26 before closed N8 shutter, y={y}")
            # Open shutters (MirrorLight Entry 2 solved: $0468=0 -> Module07 $11=5 OperateShutterDoors)
            r.c.put16(0x0468, 0)
            r.c.put(0x11, 0x05)
            for _ in range(40):
                r.frame()
                if r.c.get(0x11) == 0:
                    break
            (x2, y2), mod2 = self.walk(r, 0x04, 50)
            self.assertNotEqual(mod2, 0, f"$92 file_load solved: Link enters open N8 shutter, at ({x2},{y2})")

    def test_a0_link_walks_out_open_s_shutter(self):
        stand, link = plate_stand(PLATES[0xA0][2])
        r = self.room(0xA0, 0x95, link)
        self.latch(r, stand)
        r.set_link(*SHUTTER[0xA0]["walk_from"])
        (x, y), mod = self.walk(r, SHUTTER[0xA0]["pad"], 80)
        self.assertTrue(y >= 470 or mod == 2, f"Link walked out S, at ({x},{y}) $11={mod}")

    def test_upper_quadrant_down_into_n_door(self):
        """Transition entry: walking down from the upper quadrant enters the N-door transition
        in $A0 and control $B0; in $A6, N8 is a Small Key Door (0x1C); in $92, N8 is a
        MirrorLight shutter."""
        for room, prev in ((0xA0, 0x95), (0xB0, 0xA0)):
            with self.subTest(room=f"{room:02X}"):
                r = self.room(room, prev, (376, 170))
                r.c.put(0xA9, 1)
                r.c.put(0xAA, 0)
                (x, y), mod = self.walk(r, 0x04, 50)
                self.assertNotEqual(mod, 0, f"${room:02X}: Link enters the door transition, at ({x},{y})")
        with self.subTest(room="A6"):
            r = self.room(0xA6, 0xA0, (376, 170))
            r.c.put(0xA9, 1)
            r.c.put(0xAA, 0)
            r.c.put(0x7EF36F, 0)
            (x, y), mod = self.walk(r, 0x04, 50)
            self.assertEqual(mod, 0, f"$A6 keyless: locked N8 small-key door blocks Link, at ({x},{y})")
            self.assertGreater(y, 184, f"$A6: Link passed row 26 before locked N8 door, y={y}")
            r.c.put(0x7EF36F, 1)
            (x2, y2), mod2 = self.walk(r, 0x04, 50)
            self.assertEqual(mod2, 0x04, f"$A6 with key: N8 unlocks ($11=0x04), at ({x2},{y2}) mod={mod2}")
        with self.subTest(room="92"):
            r = self.room(0x92, 0x91, (376, 170))
            r.c.put(0xA9, 1)
            r.c.put(0xAA, 0)
            (x, y), mod = self.walk(r, 0x04, 50)
            self.assertEqual(mod, 0, f"$92 unsolved: closed N8 shutter blocks Link, at ({x},{y})")
            r.c.put16(0x0468, 0)
            r.c.put(0x11, 0x05)
            for _ in range(40):
                r.frame()
                if r.c.get(0x11) == 0:
                    break
            (x2, y2), mod2 = self.walk(r, 0x04, 50)
            self.assertNotEqual(mod2, 0, f"$92 solved: Link enters open N8 shutter, at ({x2},{y2})")

    def test_a0_control_without_farore_s_shutter_blocks(self):
        r = self.room(0xA0, 0x95, SHUTTER[0xA0]["walk_from"])
        (x, y), mod = self.walk(r, SHUTTER[0xA0]["pad"], 80)
        self.assertTrue(y <= 448 and mod == 0, f"closed S shutter stops Link, at ({x},{y}) $11={mod}")

    def test_91_each_plate_latches_and_release_closes_e_shutter(self):
        for cell in PLATES[0x91]:
            with self.subTest(plate=cell):
                stand, link = plate_stand(cell)
                r = self.room(0x91, 0x90, link)
                self.latch(r, stand)
                self.assertEqual(r.c.get16(0x0468), 0, "tag $24 saw the hold ($0468=0)")
                self.assertTrue(self.shutter_open(r, 0x91)[0], "E shutter open while held")
                for _ in range(30):                # HoldTouchGrace runs out
                    r.frame()
                r.set_link(stand[0], stand[1] - 16)
                r.frame(newpad=0x80)               # [A] within 20px releases her
                self.assertFalse(r.holding(), "Farore released")
                for _ in range(40):
                    r.frame()
                bit, cells = self.shutter_open(r, 0x91)
                self.assertEqual((r.c.get16(0x0468), bit), (1, False), "release closes the E shutter")
                self.assertIn(0xF0 | self.shutter_index(r), cells, "closed E shutter cells carry $F0|door slot")
                r.set_link(*SHUTTER[0x91]["walk_from"])
                (x, y), mod = self.walk(r, SHUTTER[0x91]["pad"], 60)
                self.assertLess(x, 470, "closed E shutter blocks Link")

    def test_91_e_shutter_closed_on_entry(self):
        """$91 E shutter is in door slot 3 (< 4, so vanilla $01:B6DF does NOT pre-open it); without
        Farore holding a plate, the lesson shutter starts closed and blocks Link."""
        r = self.room(0x91, 0x90, SHUTTER[0x91]["walk_from"])
        bit, cells = self.shutter_open(r, 0x91)
        self.assertFalse(bit, "E shutter door-open bit clear on entry (slot 3)")
        self.assertIn(0xF3, cells, f"closed E shutter cells carry $F3: {cells}")
        (x, y), mod = self.walk(r, SHUTTER[0x91]["pad"], 80)
        self.assertTrue(x < 470 and mod == 0, f"closed E shutter blocks Link without hold, at ({x},{y}) $11={mod}")

    def test_91_link_walks_out_open_e_shutter(self):
        """Latching Farore on a $91 plate opens the slot-3 E shutter and lets Link exit East."""
        stand, link = plate_stand(PLATES[0x91][0])
        r = self.room(0x91, 0x90, link)
        bit, cells = self.shutter_open(r, 0x91)
        self.assertFalse(bit, "E shutter starts closed on entry")
        self.assertIn(0xF3, cells, f"closed E shutter cells carry $F3: {cells}")
        self.latch(r, stand)
        bit, cells = self.shutter_open(r, 0x91)
        self.assertTrue(bit, "door 3 flagged open")
        self.assertFalse(any(v >= 0xF0 or v in SOLID for v in cells), f"E door cells open: {cells}")
        r.set_link(*SHUTTER[0x91]["walk_from"])
        (x, y), mod = self.walk(r, SHUTTER[0x91]["pad"], 80)
        self.assertTrue(x >= 500 or mod != 0, f"Link walked out E after Farore hold, at ({x},{y}) $11={mod}")

    def _big_key_door_try(self):
        r = self.room(0xA6, 0xA0, (120, 340))
        r.c.put(0x7EF366, 0xFF)                    # every big key (fixture inventory)
        r.c.put(0x7EF367, 0xFF)
        r.c.put(0xA9, 0)
        r.c.put(0xAA, 2)
        for _ in range(80):
            r.frame(0x08)
            if r.c.get(0x11) == 0x04:              # Module07_04_UnlockDoor
                break
        return r.c.get(0x11), r.link()

    def test_a6_big_key_door_opens_with_big_key(self):
        mod, link = self._big_key_door_try()
        self.assertEqual(mod, 0x04, f"unlock module starts, Link at {link}")

    # ---- R1: return $B0 -> $A0 ---------------------------------------------
    def test_r1_return_from_b0(self):
        arrive = (376, 432)                        # just inside the S doorway, facing north
        r = self.room(0xA0, 0xB0, arrive)
        self.assertEqual((r.c.get16(0x0468), self.shutter_open(r, 0xA0)[0]), (0, True),
                         "came-through shutter starts open ($01:B7CE)")
        r.call_short(MODULE07_02_0F)              # real end of inter-room transition
        self.assertEqual((r.c.get16(0x0468), r.c.get(0x11)), (1, 5), "vanilla closes it behind Link")
        for _ in range(30):
            r.frame()
            if r.c.get(0x11) == 0 and r.c.get16(0x0690) == 0x10:
                break
        self.assertEqual(self.shutter_open(r, 0xA0), (False, {0xF1}), "S shutter closed again")
        for _ in range(4):
            r.frame()
        self.assertTrue(r.farore_placed(), "Farore re-staged in $A0 and placed near Link")
        fx, fy = r.farore()
        self.assertLess(max(abs(fx - arrive[0]), abs(fy - arrive[1])), 40, f"Farore beside Link at ({fx},{fy})")
        self.assertFalse(r.holding(), "no hold carried across rooms (D8Farore_Prep clears it)")
        (x, y), mod = self.walk(r, 0x08, 60)      # north into the SE quadrant
        self.assertLess(y, 380, f"Link walks north from the arrival, at ({x},{y})")

    def test_r1_ne_reachable_through_n_door_landing(self):
        # After the SE->NE intraroom transition, Link lands at Y&$FE == $D8 on door type $80
        # (CalculateTransitionLanding $02:C1E5 / UnderworldTransitionLandingCoordinate).
        r = self.room(0xA0, 0x95, (376, 216))
        r.c.put(0xA9, 1)
        r.c.put(0xAA, 0)
        (x, y), mod = self.walk(r, 0x08, 50)
        self.assertLess(y, 200, f"Link passes the row-26 door frame into NE, at ({x},{y})")
        r.set_link(376, 96)
        (x, y), mod = self.walk(r, 0x08, 40)
        self.assertLess(y, 70, f"Link reaches the (46,4) stair column, at ({x},{y}) $11={mod}")

    def test_r1_presence_table_follows_into_b0(self):
        """D8Farore_Presence lists $B0 as follow. Intent (D8.md) says she is absent from $B0."""
        r = self.room(0xA0, 0x95, (376, 330))
        got = {}
        for rid in (0x91, 0xA0, 0xB0, 0xA6, 0x96):
            c, cpu = r.c, r.c.cpu
            r._prime(self.symbols["Oracle_D8Farore_Presence"])
            cpu.mf = False
            cpu.a = rid
            c.ram[0x01FD:0x0200] = bytes([0xFD, 0xFF, 0x00])
            cpu.sp = 0x01FC
            r._run(5000, lambda cpu: cpu.k == 0 and cpu.pc == 0xFFFE)
            got[rid] = cpu.a & 0xFF
        self.assertEqual(got, {0x91: 1, 0xA0: 1, 0xB0: 1, 0xA6: 1, 0x96: 0})

    # ---- R5: stair arrivals -------------------------------------------------
    def test_r5_stair_feet_are_floor_and_walkable(self):
        for room, sx, sy, other in STAIRS:
            with self.subTest(room=f"{room:02X}", stair=(sx, sy)):
                _, up, lo = real_room_state(self.wlib, self.rom, room)
                col = [up[(sy + 1) * 64 + sx + dx] for dx in (1, 2)]
                self.assertTrue(all(0x30 <= v <= 0x37 for v in col), f"stair trigger cells {col}")
                foot = (sx + 1) * 8, (sy + 3) * 8
                bad = [(c, rr, up[rr * 64 + c]) for c, rr in probe_cells(*foot) if up[rr * 64 + c] != 0]
                self.assertEqual(bad, [], "2x2 Link footprint at the stair foot is plain floor")
                self.assertEqual(sum(lo[(sy + 4 + k) * 64 + sx + 1 + j] for k in range(3) for j in range(2)), 0,
                                 "lower layer clear")
                exits = {}
                for name, pad in (("down", 0x04), ("left", 0x02), ("right", 0x01)):
                    r = self.room(room, other, foot)
                    (x, y), mod = self.walk(r, pad, 16)
                    exits[name] = max(abs(x - foot[0]), abs(y - foot[1]))
                print(f"\n${room:02X} stair ({sx},{sy}) foot {foot}: moved px {exits}")
                self.assertGreaterEqual(sum(1 for v in exits.values() if v >= 12), 2,
                                        f"at least two ways off the stair foot: {exits}")


if __name__ == "__main__" and "--dump" in sys.argv:
    a = sys.argv
    dump(a[a.index("--dump") + 1], a[a.index("--tt") + 1] if "--tt" in a else None)
    sys.exit(0)

if __name__ == "__main__":
    unittest.main()
