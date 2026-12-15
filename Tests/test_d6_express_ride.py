"""D6 Goron Mines: the Track 3 express ride through $88 and $87 in a CPU harness.

Evidence class: CPU (LakeSnes), NOT earned play.

Real code on the cart under test (OOS_TEST_ROM / OOS_TEST_SYM):
  * Collision maps: the REAL Underworld_LoadRoom (objects, Oracle MinecartTrack_ApplyCollision,
    CustomRoomCollision), Underworld_LoadCustomTileTypes and Underworld_LoadAttributeTable build
    $7F2000/$7F3000 for $87 and $88. z3ed's tile-type replay uses vanilla tables and is not used.
  * Sprites: the REAL Underworld_ResetSprites ($09C114) loads each room's list ($88: A3 Track 3
    cart at (44,26); $87: B0 SwitchTrack ch2 at (44,26), AF Mineswitch ch2 and express lever).
  * Each frame runs the REAL Link_Main ($078000) and the REAL Sprite_Main ($068328): Minecart
    boarding (B press), Move<dir>, D6Cart_ExpressSpeed, DragPlayer, HandleTileDirections
    (switch, T, corner, stop), StopCart.
  * The $88 -> $87 crossing: the cart reaching $88's west edge is real; the module-07 room
    transition is NOT modelled. The $87 half starts with the REAL MinecartFollower_TransitionToSprite
    (followers.asm) + Sprite_Minecart_Prep spawning the ridden cart where Link enters.

Fixtures (harness, not ROM): RAM flags D6CrewFlags $7EF448 and SwitchRam $0242; the camera
($E2/$E8) follows Link each frame (stands in for the dungeon camera/NMI); Link's entry point in
$87 after the transition; one map fixture ((44,43)/(45,43) = B1, marked) to reach the rest of the
route past the cell that the real map sends east.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_webs_and_lilypads as W  # noqa: E402
from test_fortress_tingle_and_split_arena import CompiledHarness, ROM_PATH, SYM_PATH, load_symbols  # noqa: E402

LINK_MAIN = 0x078000
SPRITE_MAIN = 0x068328
UNDERWORLD_RESET_SPRITES = 0x09C114
LABELS = {"LoadDefaultTileTypes": 0x0E97D9, "Underworld_LoadRoom": 0x01873A,
          "Underworld_LoadCustomTileTypes": 0x0E942A, "Underworld_LoadAttributeTable": 0x01B8BF}
for _i, _n in enumerate(["Sprite_CheckActive", "Sprite_PrepOamCoord", "Sprite_OAM_AllocateDeferToPlayer",
                         "OAM_AllocateFromRegionB", "Sprite_Get_16_bit_Coords", "Sprite_PlayerCantPassThrough",
                         "Sprite_CheckDamageFromPlayer", "Sprite_GetTileAttr"]):
    LABELS[_n] = 0xFE8000 + _i
FRAME_STEPS = 400_000
CREW = 0x7EF448
RESCUED_ON = 0x12       # bit1 Brakeman rescued + bit4 express lever on (play f1466110)
RESCUED_OFF = 0x02      # lever hit again (play f1470788)
STALE_ON = 0x10         # express bit without the rescue
SWITCH_CH2 = 0x0242     # SwitchRam[2]
EXPRESS, ORDINARY = 6, 3  # px/frame (96 and 48 in 4.4)
PAD_UP, PAD_DOWN, PAD_LEFT, PAD_RIGHT = 0x08, 0x04, 0x02, 0x01
NORTH, EAST, SOUTH, WEST = 0, 1, 2, 3
SWITCH = (352, 208)     # $87 (44,26) D1 + B0 SwitchTrack ch2
T_CELL = (44, 48)       # $87 BC (custom collision)
STOP87 = (48, 48)       # $87 BA
CORNER = (16, 48)       # $87 B2
STOP88 = (44, 26)       # $88 BA, Track 3 start
DIVERT = (44, 43)       # $87 BC from the suspended-straight graphics; row 42 is carpet trim


def real_room_maps(lib, rom, room):
    h = W.Harness(lib, rom, dict(LABELS))
    h.reset_ram()
    for i in range(0x120):
        h.put(0x7EFB40 + i, 0xFF)            # torch table terminator the game has in SRAM
    h.put16(0xA0, room)
    h.call("LoadDefaultTileTypes", long=True)
    h.call("Underworld_LoadRoom", long=True, limit=3_000_000)
    h.call("Underworld_LoadCustomTileTypes", long=True, limit=3_000_000)
    h.call("Underworld_LoadAttributeTable", long=True, limit=3_000_000)
    b = 0x7F2000 - 0x7E0000
    return bytes(h.ram[b:b + 0x2000])


class Ride:
    """One room session: real map, real sprite load, real per-frame Link_Main + Sprite_Main."""

    def __init__(self, test, lib, rom, symbols, room, maps, link_xy, crew, sw2):
        self.lib, self.room = lib, room
        self.bx, self.by = (room & 0x0F) * 0x200, (room >> 4) * 0x200
        self.c = c = CompiledHarness(lib, rom, symbols, default_db=0)
        test.addCleanup(c.close)
        c.ram[0x12000:0x14000] = maps
        c.put16(0xA0, room)
        c.put16(0x048E, room)
        c.put(0x1B, 1)
        c.put(0x10, 0x07)
        c.put(0xEE, 0)
        c.put16(0xEC, 0x01F8)
        c.put(CREW, crew)
        c.put(SWITCH_CH2, sw2)
        self.set_link(*link_xy)
        self.camera()
        self.call_long(UNDERWORLD_RESET_SPRITES, 80_000)
        self.cart = next((s for s in range(16) if c.get(0x0DD0 + s) and c.get(0x0E20 + s) == 0xA3
                          and c.get(0x0E30 + s) == 3), None)
        self.trace = []

    def call_long(self, addr, limit=FRAME_STEPS, db=0):
        c, cpu = self.c, self.c.cpu
        cpu.mf = cpu.xf = True
        cpu.a = cpu.x = cpu.y = 0
        cpu.db, cpu.dp = db, 0
        cpu.k, cpu.pc = addr >> 16, addr & 0xFFFF
        c.ram[0x01FD:0x0200] = bytes([0xFD, 0xFF, 0x00])   # RTL to $00:FFFE
        cpu.sp = 0x01FC
        for _ in range(limit):
            if cpu.k == 0 and cpu.pc == 0xFFFE:
                return
            self.lib.cpu_runOpcode(c.p)
        raise TimeoutError(f"${addr:06X} did not return in {limit} opcodes (PC ${cpu.k:02X}:{cpu.pc:04X})")

    def camera(self):
        """Fixture: the camera follows Link inside the room (the game's camera/NMI is not modelled)."""
        lx, ly = self.link()
        self.c.put16(0xE2, self.bx + max(0, min(0x100, lx - 0x78)))
        self.c.put16(0xE8, self.by + max(0, min(0x100, ly - 0x70)))

    def enter_riding(self, x, y, direction):
        """$87/$88 entry: the REAL MinecartFollower_TransitionToSprite respawns the ridden Track 3 cart."""
        c = self.c
        c.stubs.pop(c.addr("Sprite_SpawnDynamically"), None)   # real allocator
        self.set_link(x, y)
        self.camera()
        c.put(0x7EF3CC, 0x0B)          # minecart follower (CheckForFollowerInterroomTransition)
        c.put(0x35, 1)                 # !LinkInCart, still set from the previous room
        c.put(0x02F5, 2)               # LinkSomaria as boarding left it
        c.put(0x07E8, 3)               # !MinecartTrackCache
        c.put(0x07E9, direction)       # !MinecartDirectionCache
        c.put16(0x07EA, 0x0F)          # previous room's slot (retire check sees another room)
        self.call_long(c.addr("MinecartFollower_TransitionToSprite"), 200_000, db=0x2C)
        self.cart = next((s for s in range(16) if c.get(0x0DD0 + s) == 9 and c.get(0x0E20 + s) == 0xA3
                          and c.get(0x0E30 + s) == 3), None)
        return self.cart

    def frame(self, pad=0, press=0):
        c = self.c
        c.put(0x1A, (c.get(0x1A) + 1) & 0xFF)
        c.put(0xF0, pad)
        c.put(0xF2, 0)
        c.put(0xF4, press)
        c.put(0xF6, 0)
        self.call_long(LINK_MAIN)
        self.camera()
        self.call_long(SPRITE_MAIN)
        s = self.cs()
        self.trace.append(s)
        return s

    def set_link(self, x, y):
        self.c.put16(0x22, self.bx + x)
        self.c.put16(0x20, self.by + y)

    def link(self):
        return self.c.get16(0x22) - self.bx, self.c.get16(0x20) - self.by

    def cs(self):
        c, s = self.c, self.cart
        x = (c.get(0x0D30 + s) << 8 | c.get(0x0D10 + s)) - self.bx
        y = (c.get(0x0D20 + s) << 8 | c.get(0x0D00 + s)) - self.by
        return {"x": x, "y": y, "act": c.get(0x0D80 + s), "dir": c.get(0x0DB0 + s),
                "xs": c.get(0x0D50 + s), "ys": c.get(0x0D40 + s), "state": c.get(0x0DD0 + s),
                "tile": c.get(0x0FA5), "cell": ((x & ~7) >> 3, (y & ~7) >> 3),
                "link": self.link(), "riding": c.get(0x35), "ls": c.get(0x5D), "quad": c.get(0xAA)}

    def run(self, pad=lambda s: 0, until=lambda s: False, frames=600):
        s = self.cs()
        for _ in range(frames):
            s = self.frame(pad(s))
            if until(s):
                return s
        return s


def turns(trace):
    """(cell, new direction) for every frame the cart's direction changed."""
    out, prev = [], None
    for s in trace:
        if s["dir"] != prev and s["act"] in (2, 3, 4, 5):
            out.append((s["cell"], s["dir"]))
        prev = s["dir"] if s["act"] in (2, 3, 4, 5) else prev
    return out


def steps(trace, axis, direction=None, where=lambda s: True):
    """Distinct displacements on that axis between consecutive moving frames (turn frames excluded)."""
    out = set()
    for a, b in zip(trace, trace[1:]):
        if (a["act"] == b["act"] and b["act"] in (2, 3, 4, 5) and a["dir"] == b["dir"]
                and direction in (None, b["dir"]) and where(b)):
            d = b[axis] - a[axis]
            if d:
                out.add(abs(d))
    return out


class D6ExpressRideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.symbols = load_symbols(SYM_PATH)
        if "Oracle_D6Cart_ExpressSpeed" not in cls.symbols:
            raise unittest.SkipTest("cart predates the D6 express (c8870073b)")
        lib = W.lakesnes_lib()
        cls.maps = {r: real_room_maps(lib, cls.rom, r) for r in (0x87, 0x88)}

    def ride(self, room, link_xy, crew=RESCUED_ON, sw2=1, maps=None):
        return Ride(self, self.lib, self.rom, self.symbols, room, maps or self.maps[room], link_xy, crew, sw2)

    def cell(self, room, x, y, maps=None):
        return (maps or self.maps[room])[y * 64 + x]

    def fixed87(self):
        """Fixture: the two cells the real map leaves as South-T BC, set to vertical straight B1.

        On a cart whose $87 custom collision already has B1 there (the proposed fix), this is
        the real map unchanged."""
        m = bytearray(self.maps[0x87])
        for x in (44, 45):
            m[DIVERT[1] * 64 + x] = 0xB1
        return bytes(m)

    # ---- $88: board Track 3 and ride west to the edge ---------------------------------
    def board88(self, crew=RESCUED_ON):
        r = self.ride(0x88, (352, 197), crew=crew)
        self.assertIsNotNone(r.cart, "real sprite load placed the Track 3 cart")
        self.assertEqual((r.cs()["x"], r.cs()["y"]), (352, 208))
        r.frame()                         # prep/settle frame
        s = r.frame(press=0x80)           # B: real Minecart_WaitHoriz boarding
        self.assertEqual((s["act"], s["dir"], s["riding"]), (5, WEST, 1), "boarded, moving west")
        return r

    def test_game_built_maps_have_the_route_cells(self):
        self.assertEqual(self.cell(0x88, *STOP88), 0xBA)
        self.assertEqual({self.cell(0x88, x, 26) for x in range(24, 36)}, {0x20}, "$88 y=26 crosses pit 24-35")
        self.assertEqual(self.cell(0x87, 44, 26), 0xD1, "switch BL")
        self.assertEqual(self.cell(0x87, *T_CELL), 0xBC)
        self.assertEqual(self.cell(0x87, *STOP87), 0xBA)
        self.assertEqual(self.cell(0x87, *CORNER), 0xB2)
        self.assertEqual({self.cell(0x87, 62, 26), self.cell(0x87, 63, 26)}, {0xB0}, "$87 east mouth on y=26")
        # The bug: the suspended straight at (44,42) lost its top row to carpet trim 0x034, so
        # MinecartTrack_StampFixedStraight does not normalise it and the bottom row stays BC.
        self.assertEqual((self.cell(0x87, 44, 42), self.cell(0x87, 44, 43), self.cell(0x87, 45, 43)), (0x00, 0xBC, 0xBC))

    def test_88_express_west_over_the_pit_to_the_edge(self):
        r = self.board88()
        s = r.run(until=lambda s: s["x"] <= 4)
        self.assertLessEqual(s["x"], 4, f"cart reached $88 west edge (stopped at {s['x']},{s['y']})")
        self.assertEqual(steps(r.trace, "x"), {EXPRESS}, "6 px/frame the whole way")
        over_pit = [t for t in r.trace if 24 <= t["cell"][0] <= 35]
        self.assertTrue(over_pit and all(t["riding"] == 1 and t["ls"] == 0 for t in over_pit),
                        "Link stays seated (no fall) over the pit cells 24-35")
        self.assertTrue(all(t["y"] == 208 and t["dir"] == WEST for t in r.trace))
        self.assertTrue(all(abs((t["link"][0]) - t["x"]) <= 8 for t in r.trace[2:]), "Link dragged with the cart")
        print(f"\n$88 W: {len(r.trace)} frames 352->{s['x']}, steps {steps(r.trace, 'x')}, link {s['link']}")

    def test_88_control_ordinary_speed(self):
        for crew in (RESCUED_OFF, STALE_ON, 0x00):
            with self.subTest(crew=hex(crew)):
                r = self.board88(crew)
                r.run(until=lambda s: s["x"] <= 4)
                self.assertEqual(steps(r.trace, "x"), {ORDINARY}, "3 px/frame without the express")

    # ---- $87: switch, south leg, T, corner, stop -----------------------------------------
    def enter87(self, sw2=1, crew=RESCUED_ON, maps=None, x=500):
        r = self.ride(0x87, (x, 200), crew=crew, sw2=sw2, maps=maps)
        self.assertIsNotNone(r.enter_riding(x, 200, WEST), "real TransitionToSprite spawned the ridden cart")
        s = r.cs()
        self.assertEqual((s["x"], s["y"], s["act"], s["dir"]), (x, 208, 5, WEST))
        return r

    def test_87_switch_on_turns_south_and_crosses_midline(self):
        r = self.enter87(sw2=1)
        r.run(until=lambda s: s["y"] >= 300)
        t = turns(r.trace)
        self.assertIn(((44, 26), SOUTH), t, f"switch (44,26) ch2=1 sends the cart south: {t}")
        self.assertEqual(steps(r.trace, "x", WEST), {EXPRESS})
        self.assertEqual(steps(r.trace, "y", SOUTH), {EXPRESS})
        south = [x for x in r.trace if x["dir"] == SOUTH]
        self.assertTrue(all(x["x"] == 352 for x in south), "x=44 rail")
        self.assertTrue(all(x["riding"] == 1 and x["ls"] == 0 for x in r.trace), "Link seated throughout")
        offs = {x["y"] - x["link"][1] for x in south[2:]}
        self.assertTrue(all(6 <= o <= 14 for o in offs), f"Link stays on the seat across the y=256 midline: {offs}")
        self.assertEqual({x["quad"] for x in south if x["link"][1] > 270}, {2}, "quadrant follows Link south of the midline")

    def test_87_switch_off_runs_north_to_the_77_edge(self):
        r = self.enter87(sw2=0)
        s = r.run(until=lambda s: s["y"] <= 4)
        self.assertIn(((44, 26), NORTH), turns(r.trace), "ch2=0: north at the switch")
        self.assertLessEqual(s["y"], 4, "reaches $87 north edge (toward $77)")
        self.assertEqual(steps(r.trace, "y", NORTH), {EXPRESS})

    def test_87_south_leg_real_map_leaves_the_rail_at_44_43(self):
        """BUG (real map): southbound, no input, the cart turns EAST at (44,43) and never reaches (44,48)."""
        r = self.enter87(sw2=1)
        s = r.run(until=lambda s: s["act"] in (0, 1, 6) or s["y"] >= 384)
        t = turns(r.trace)
        self.assertIn((DIVERT, EAST), t, f"turns: {t}")
        self.assertNotIn(T_CELL, [c for c, _ in t])
        self.assertLess(max(x["y"] for x in r.trace), 384 - 8, "never reached row 48")
        print(f"\n$87 S (real map): turns {t}; end cart ({s['x']},{s['y']}) act {s['act']} "
              f"cell {s['cell']} link {s['link']} riding {s['riding']}")
        held = self.enter87(sw2=1)
        held.run(pad=lambda s: PAD_DOWN if s["dir"] == SOUTH else 0,
                 until=lambda s: s["act"] in (0, 1, 6) or s["y"] >= 384)
        self.assertIn((DIVERT, EAST), turns(held.trace), "holding Down does not help: BC filters Down")
        slow = self.enter87(sw2=1, crew=RESCUED_OFF)
        slow.run(until=lambda s: s["act"] in (0, 1, 6) or s["y"] >= 384)
        self.assertIn((DIVERT, EAST), turns(slow.trace), "ordinary speed diverts too: not caused by the express")

    def test_87_fixture_south_leg_t_default_east_to_stop(self):
        r = self.enter87(sw2=1, maps=self.fixed87())
        s = r.run(until=lambda s: s["act"] in (0, 1, 6))
        t = turns(r.trace)
        self.assertIn((T_CELL, EAST), t, f"T (44,48) southbound default east: {t}")
        self.assertEqual((s["act"], s["cell"], s["dir"]), (0, STOP87, WEST), "stopped on BA (48,48), faces west")
        self.assertEqual(s["riding"], 0, "Link released at the stop")
        self.assertEqual(r.c.get(0x5D), 0)
        self.assertEqual(steps(r.trace, "y", SOUTH), {EXPRESS})

    def test_87_fixture_west_turn_corner_and_south_exit(self):
        r = self.enter87(sw2=1, maps=self.fixed87())
        s = r.run(pad=lambda s: PAD_LEFT if s["dir"] == SOUTH and s["y"] >= 360 else 0,
                  until=lambda s: s["y"] >= 500 or s["act"] in (0, 1, 6))
        t = turns(r.trace)
        self.assertIn((T_CELL, WEST), t, f"Left at the T turns west: {t}")
        self.assertIn((CORNER, SOUTH), t, "corner (16,48) turns south")
        self.assertGreaterEqual(s["y"], 500, f"reaches $87 south edge (toward $97), at {s['cell']}")
        self.assertEqual(s["riding"], 1)
        self.assertEqual(steps(r.trace, "x", WEST), {EXPRESS})

    # ---- reverse: $87 stop -> switch -> $88 ----------------------------------------------
    def test_87_reverse_from_stop_north_through_switch_east(self):
        r = self.enter87(sw2=1, maps=self.fixed87())
        r.run(until=lambda s: s["act"] in (0, 1, 6))
        r.c.ram[0x12000:0x13000] = self.maps[0x87][:0x1000]     # back to the REAL map for the return
        r.trace.clear()
        for _ in range(0x48):                                   # SprTimerA $40 board lockout
            r.frame()
        s = r.frame(press=0x80)
        self.assertEqual((s["act"], s["dir"], s["riding"]), (5, WEST, 1), "boarded at (48,48), west")
        s = r.run(pad=lambda s: PAD_UP if s["dir"] == WEST else 0,
                  until=lambda s: s["x"] >= 500 or s["act"] in (0, 1, 6))
        t = turns(r.trace)
        self.assertIn((T_CELL, NORTH), t, f"Up at the T: north: {t}")
        self.assertIn(((44, 26), EAST), t, "switch ch2=1 northbound turns east")
        self.assertNotIn(DIVERT, [c for c, _ in t], "northbound passes (44,43)")
        self.assertGreaterEqual(s["x"], 500, f"reaches $87 east edge (toward $88), at {s['cell']}")
        self.assertEqual(steps(r.trace, "y", NORTH), {EXPRESS})
        self.assertEqual(steps(r.trace, "x", EAST, lambda x: x["y"] == 208), {EXPRESS})

    def test_88_reverse_entry_east_to_the_track3_stop(self):
        r = self.ride(0x88, (4, 200))
        r.c.put(0x0DD0 + r.cart, 0)                             # the parked Track 3 cart left with Link
        self.assertIsNotNone(r.enter_riding(4, 200, EAST))
        s = r.run(until=lambda s: s["act"] in (0, 1, 6))
        self.assertEqual((s["act"], s["cell"], s["riding"]), (0, STOP88, 0), f"stops on BA (44,26): {s}")
        self.assertEqual(steps(r.trace, "x"), {EXPRESS})
        self.assertTrue(all(t["ls"] == 0 for t in r.trace), "no fall over the pit")

    def test_87_control_ordinary_speed_every_leg(self):
        r = self.enter87(sw2=0, crew=RESCUED_OFF)
        r.run(until=lambda s: s["y"] <= 4)
        self.assertEqual(steps(r.trace, "x", WEST), {ORDINARY})
        self.assertEqual(steps(r.trace, "y", NORTH), {ORDINARY})
        r = self.enter87(sw2=1, crew=RESCUED_OFF, maps=self.fixed87())
        r.run(until=lambda s: s["act"] in (0, 1, 6))
        self.assertEqual(steps(r.trace, "y", SOUTH), {ORDINARY})
        self.assertEqual(r.cs()["cell"], STOP87, "same route at ordinary speed")


if __name__ == "__main__":
    unittest.main()
