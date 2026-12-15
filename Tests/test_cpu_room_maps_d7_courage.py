"""D7 (Dragon Ship) and Shrine of Courage route claims re-checked on CPU-built collision maps.

Both static route reviews (scratch d7-route-1214, courage-route-1214) used z3ed's tile-type replay,
which reads the VANILLA attribute tables on the live editable ROM. The cart loads Oracle's expanded
tables (Underworld_LoadCustomTileTypes), so the replay is wrong by hundreds of cells per room
(e.g. $43: 466 floor cells shown as wall). These tests rebuild each room with the cart's real
Underworld_LoadRoom + LoadCustomTileTypes + LoadAttributeTable (Tests/cpu_room_map.py), for both
crystal-peg states, and re-run the reviews' reachability claims with a multi-room 2x2 flood.

Evidence class: CPU (LakeSnes) maps + static flood, NOT earned play. The C4 sword test runs the real
Link_Main and Sprite_Main per frame. Not modelled: Hookshot, Somaria, enemy tags firing, pushed blocks.
Door/stair/sprite positions come from z3ed dungeon-describe-room
(Tests/progression/cpu_route_rooms_d7_courage.json).

OOS_TEST_ROM / OOS_TEST_SYM name the compiled cart and symbols (skips cleanly without them).
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpu_room_map as M  # noqa: E402
from test_fortress_tingle_and_split_arena import CompiledHarness, ROM_PATH, SYM_PATH, load_symbols  # noqa: E402

ROOM_DATA = Path(__file__).resolve().parent / "progression" / "cpu_route_rooms_d7_courage.json"
COURAGE = "53 43 33 32 17 07 63 42 44 52 54 23 34 16 18 06 08 62 64 73".split()
D7 = "D6 D5 C5 C6 B6 A1 B2 A2 C7 B5 B7 C4 C3 B3 B4 A4 A3 A5 B1 C1 C2 D4 D7 C8 B8 A6 A7 94 95 96 97".split()
COURAGE_START = [(0x53, 30, 56)]          # $53 dungeon entrance hall, north of the exit door
D7_START = [(0xD6, 47, 56)]               # D6 entrance, north of the exit door (46,58)
FEATHER = 5                               # cells per hop the D7 checks allow (40 px aligned; reach 51 px)
LINK_MAIN, SPRITE_MAIN, RESET_SPRITES = 0x078000, 0x068328, 0x09C114


def _desc(rooms):
    data = json.loads(ROOM_DATA.read_text())["rooms"]
    return {int(r, 16): data[r] for r in rooms}


class _Base(unittest.TestCase):
    ROOMS: list[str] = []

    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        W, lib = M.lakesnes()
        if lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.maps = {0: {}, 1: {}}
        for r in cls.ROOMS:
            built = M.cpu_room_maps(lib, cls.rom, int(r, 16), W)
            for peg in (0, 1):
                cls.maps[peg][int(r, 16)] = built[peg][0]
        cls.desc = _desc(cls.ROOMS)
        cls.switches = M.switch_cells(cls.desc)

    def world(self, peg=0, extra=(), opened=(), feather=0, maps=None):
        P = M.default_passable(swim=True, keys=True, lift=True) | set(extra)
        w = M.CpuWorld((maps or self.maps)[peg], P)
        w.add_doors(self.desc)
        w.opened = set(opened)
        w.add_stairs(self.desc)
        w.feather = feather
        return w

    def worlds(self, maps=None, **kw):
        return {p: self.world(p, maps=maps, **kw) for p in (0, 1)}

    def cell(self, room, x, y, peg=0):
        return self.maps[peg][room][y * 64 + x]


class CartTileTableTests(unittest.TestCase):
    def test_link_handlers_b0_bd_walkable_and_pegs(self):
        if not ROM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM missing ({ROM_PATH})")
        t = M.behavior_table(ROM_PATH.read_bytes())
        for v in range(0xB0, 0xBE):
            self.assertEqual(t[v], t[0x00], f"type {v:02X} uses the floor handler (vanilla: pit)")
        self.assertEqual(t[0x66], t[0x00], "lowered peg 66 = floor handler")
        self.assertNotIn(t[0x67], (t[0x00], t[0x01]), "raised peg 67 has its own handler")
        self.assertNotEqual(t[0x20], t[0x00], "pit 20 is not floor")


class CourageRouteTests(_Base):
    ROOMS = COURAGE

    def test_53_west_corridor_crosses_to_43_at_the_edge(self):
        for y in range(0, 8):
            self.assertEqual({self.cell(0x53, 5, y), self.cell(0x53, 6, y)}, {0x00}, f"$53 (5-6,{y}) floor")
        for y in range(54, 64):
            self.assertEqual({self.cell(0x43, 5, y), self.cell(0x43, 6, y)}, {0x00}, f"$43 (5-6,{y}) floor")
        w = self.world()
        seen = w.flood(COURAGE_START)
        self.assertIn((0x43, 5, 61), seen)
        self.assertIn("53(5,1)->43(5,61)", M.World.hops(seen, (0x43, 5, 61)))

    def test_63_is_reached_on_foot_from_53(self):
        seen = self.world().flood(COURAGE_START)
        hits = [p for p in seen if p[0] == 0x63]
        self.assertTrue(hits, "$63 reachable without the $07 warp")
        self.assertIn("53(10,61)->63(10,1)", M.World.hops(seen, min(hits)))

    def test_43_stairs_to_33_need_peg_state_1(self):
        seen0 = self.world(0).flood(COURAGE_START)
        seen1 = self.world(1).flood(COURAGE_START)
        self.assertFalse(any(p[0] == 0x33 for p in seen0), "start state 0: raised pegs at $43 (11-12,19-20)")
        self.assertTrue(any(p[0] == 0x33 for p in seen1))
        self.assertEqual(self.cell(0x43, 11, 19, 0), 0x67)

    def test_33_peg_236_stays_orange_and_restored_switches_solve_to_32(self):
        """Root fix for $33: peg #236 stays 0xFD3 Orange; restored 0x1E switches (1,22) & (27,14) solve to $32."""
        from collections import deque

        # Peg #236 at (19..20, 33..34) remains Orange (lowered 0x66 in peg=0, raised 0x67 in peg=1)
        for x, y in ((19, 33), (20, 33), (19, 34), (20, 34)):
            self.assertEqual(self.cell(0x33, x, y, 0), 0x66)
            self.assertEqual(self.cell(0x33, x, y, 1), 0x67)
        sw_coords = {(s["x"], s["y"]) for s in self.desc[0x33]["sprites"] if s["sprite_id"] == "0x1E"}
        self.assertTrue({(1, 22), (27, 14)}.issubset(sw_coords), f"restored 0x1E switches missing: {sw_coords}")

        # $33 has a real interior west corridor at x=2..3 bounded by walls at x=1 and x=4 (not a doorway band).
        class _InteriorCorridorWorld(M.CpuWorld):
            @staticmethod
            def lateral_in_band(c, r, dc, dr) -> bool:
                nc, nr = c + dc, r + dr
                if dc and ((r <= 1 and nr <= 1) or (r >= 61 and nr >= 61)):
                    return True
                if dr and ((c <= 1 and nc <= 1) or (c >= 61 and nc >= 61)):
                    return True
                return False

        P = M.default_passable(swim=True, keys=True, lift=True)
        W = {}
        for peg in (0, 1):
            w = _InteriorCorridorWorld(self.maps[peg], P)
            w.add_doors(self.desc)
            w.add_stairs(self.desc)
            W[peg] = w

        def bomb_flood(switches, max_bomb_steps):
            seen = {}
            dq = deque()
            for s in COURAGE_START:
                st = (s, 0)
                if W[0].ok(*s):
                    seen[st] = None
                    dq.append(st)
            while dq:
                p, peg = dq.popleft()
                w = W[peg]
                nxt = [(q, peg) for q in w.neighbours(p)]
                if any(M.can_hit(w, p, sw, "ranged") for sw in switches.get(p[0], ())):
                    if W[1 - peg].ok(*p):
                        nxt.append((p, 1 - peg))
                if any(M.can_hit(w, p, sw, "melee") for sw in switches.get(p[0], ())):
                    bdq = deque([(p, 0)])
                    bseen = {p}
                    while bdq:
                        bp, d = bdq.popleft()
                        if W[1 - peg].ok(*bp):
                            nxt.append((bp, 1 - peg))
                        if d < max_bomb_steps:
                            for bq in w.neighbours(bp):
                                if bq[0] == p[0] and bq not in bseen:
                                    bseen.add(bq)
                                    bdq.append((bq, d + 1))
                for st in nxt:
                    if st not in seen:
                        seen[st] = (p, peg)
                        dq.append(st)
            return seen

        front = W[0].stair_front[(0x33, 52, 45)]
        seen = bomb_flood(self.switches, max_bomb_steps=15)
        self.assertTrue(any(k[0] == front for k in seen), "$33 stair (52,45) reachable via restored switches + timed bomb")
        self.assertTrue(any(k[0][0] == 0x32 for k in seen), "$32 (Big Key chest) reached with peg #236 Orange")

        # Negative control: stripping the 2 restored switches breaks the route even with max_bomb_steps=28
        sw_no_restored = dict(self.switches)
        sw_no_restored[0x33] = [sw for sw in self.switches[0x33] if sw not in {(2, 44), (54, 28)}]
        seen_broken = bomb_flood(sw_no_restored, max_bomb_steps=28)
        self.assertFalse(any(k[0] == front for k in seen_broken), "control without restored switches must fail")

    def test_33_all_pegs_lowered_upper_bound_reaches_the_stair(self):
        low = {0: {r: bytes(0x00 if b == 0x67 else b for b in m) for r, m in self.maps[0].items()}}
        w = self.world(0, maps=low)
        self.assertIn(w.stair_front[(0x33, 52, 45)], w.flood(COURAGE_START))


class D7RouteTests(_Base):
    ROOMS = D7

    def test_c7_uses_nw_kill_tag_and_b7_paired_fix(self):
        for x, y, t in ((25, 16, 0xC0), (39, 18, 0xC1), (23, 29, 0xC2), (46, 36, 0xC3)):
            self.assertEqual({self.cell(0xC7, x + dx, y + dy) for dx in (0, 1) for dy in (0, 1)}, {t})
        self.assertEqual(self.desc[0xC7]["tag1"], 0x01, "C7 NW Stalfos kill opens N shutter")
        self.assertEqual(self.desc[0xB7]["tag1"], 0x01, "B7 NW kill opens W shutter (slot 0)")
        b7_south = [d for d in self.desc[0xB7]["doors"] if d["direction"] == "South" and d["tile_x"] == 14]
        self.assertEqual([d["type"] for d in b7_south], ["Normal Door"], "B7 S (14,58) is Normal Door (0 softlock)")

    def test_d6_halves_join_only_by_five_cell_pit_hops(self):
        for x0 in (21, 38):
            for y in range(51, 55):
                self.assertEqual({self.cell(0xD6, x, y) for x in range(x0, x0 + 5)}, {0x20}, f"pit x{x0} row {y}")
        for hop in (0, 4):
            seen = self.world(feather=hop).flood(D7_START)
            self.assertEqual({p[0] for p in seen}, {0xD6}, f"hop {hop} cells: stuck in D6")
        seen = self.world(feather=FEATHER).flood(D7_START)
        self.assertIn(0xD5, {p[0] for p in seen})

    def _reach(self, opened=(), extra=()):
        W = self.worlds(feather=FEATHER, opened=opened, extra=extra)
        return W, {k[0] for k in M.peg_flood(W, self.switches, D7_START, "melee", 0)}

    def test_c7_torch_shutter_cannot_be_opened_from_c7(self):
        W, R = self._reach()
        c7 = [p for p in R if p[0] == 0xC7]
        self.assertTrue(c7)
        torches = [(25, 16), (39, 18), (23, 29), (46, 36)]
        adjacent = [t for t in torches if any(abs(p[1] - t[0]) <= 3 and abs(p[2] - t[1]) <= 3 for p in c7)]
        in_line = [t for t in torches if any(M.can_hit(W[0], p, t, "ranged") for p in c7)]
        self.assertEqual(adjacent, [], "no torch is next to a reachable footprint (Lamp)")
        self.assertEqual(in_line, [(25, 16), (39, 18)], "Fire Rod line: 2 of 4")

    def test_b7_map_chest_needs_an_opened_shutter(self):
        front = [(0xB7, 15, 13), (0xB7, 14, 13), (0xB7, 16, 13)]
        _, R = self._reach()
        self.assertFalse(any(p[0] == 0xB7 for p in R), "B7 closed: C7 N / B7 W are shutters")
        for opened in (("B6@46,36", "B7@2,15"), ("C7@14,4",)):
            _, R = self._reach(opened=opened)
            self.assertTrue(any(p in R for p in front), f"Map chest front reached with {opened}")

    def test_b6_se_chamber_exit_is_the_tag4_shutter(self):
        _, R = self._reach()
        se = [p for p in R if p[0] == 0xB6 and p[1] >= 37 and 39 <= p[2] <= 52]
        ne = [p for p in R if p[0] == 0xB6 and p[1] >= 37 and p[2] <= 26]
        self.assertTrue(se, "SE chamber reached (C6 N door -> B6 S door (46,58))")
        self.assertFalse(ne, "B6 NE not reached while the (46,36) shutter is closed")
        _, R = self._reach(opened=("B6@46,36",))
        self.assertTrue(any(p[0] == 0xB6 and p[1] >= 37 and p[2] <= 26 for p in R))
        self.assertTrue(any(p[0] == 0xB2 for p in R), "B6 NE stair (46,4) -> B2")

    def test_c4_west_half_not_reached_without_hookshot_or_somaria(self):
        _, R = self._reach(extra=("shutter", "bkdoor", "block"))
        c4 = [p for p in R if p[0] == 0xC4]
        self.assertTrue(c4)
        self.assertGreaterEqual(min(p[1] for p in c4), 36, "only the C4 east block is reached")
        self.assertFalse(R & {(0xC3, c, r) for c in range(63) for r in range(63)}, "C3 not reached")
        self.assertEqual(self.cell(0xC4, 26, 28), 0x27, "C4 walls are 0x27 (Hookshottables)")


class C4SwitchSwordTests(unittest.TestCase):
    """Real Link_Main + Sprite_Main: hit C4's PegSwitch 0x1E at (400,336) from the east corridor."""

    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        W, lib = M.lakesnes()
        if cls.lib is None or lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.syms = load_symbols(SYM_PATH)
        built = M.cpu_room_maps(lib, cls.rom, 0xC4, W)
        cls.up, cls.lo = built[0]

    def swing(self, x, y, sword, hearts=0x10, press=True, face=4):
        c = CompiledHarness(self.lib, self.rom, self.syms, default_db=0)
        self.addCleanup(c.close)
        bx, by = 0x04 * 0x200, 0x0C * 0x200
        c.ram[0x12000:0x13000] = self.up
        c.ram[0x13000:0x14000] = self.lo
        for a, v in ((0xA0, 0xC4), (0x048E, 0xC4)):
            c.put16(a, v)
        c.put(0x1B, 1)
        c.put(0x10, 7)
        c.put(0xEE, 0)
        c.put16(0xEC, 0x01F8)
        c.put16(0xE2, bx + 0x100)
        c.put16(0xE8, by + 0x100)
        c.ram[0x7EF359 - 0x7E0000] = sword
        c.ram[0x7EF36C - 0x7E0000] = 0x18
        c.ram[0x7EF36D - 0x7E0000] = hearts
        c.put16(0x22, bx + x)
        c.put16(0x20, by + y)

        def call(addr):
            cpu = c.cpu
            cpu.mf = cpu.xf = True
            cpu.a = cpu.x = cpu.y = 0
            cpu.db = cpu.dp = 0
            cpu.k, cpu.pc = addr >> 16, addr & 0xFFFF
            c.ram[0x01FD:0x0200] = bytes([0xFD, 0xFF, 0x00])
            cpu.sp = 0x01FC
            for _ in range(200_000):
                if cpu.k == 0 and cpu.pc == 0xFFFE:
                    return
                self.lib.cpu_runOpcode(c.p)
            raise TimeoutError(f"${addr:06X}")

        def frame(pad=0, new=0):
            c.put(0x1A, (c.get(0x1A) + 1) & 0xFF)
            c.put(0xF0, pad)
            c.put(0xF2, 0)
            c.put(0xF4, new)
            c.put(0xF6, 0)
            call(LINK_MAIN)
            call(SPRITE_MAIN)

        call(RESET_SPRITES)
        sw = [s for s in range(16) if c.get(0x0DD0 + s) and c.get(0x0E20 + s) == 0x1E
              and (c.get(0x0D30 + s) << 8 | c.get(0x0D10 + s)) - bx == 400]
        self.assertTrue(sw, "real sprite load placed the PegSwitch at x=400")
        frame()
        c.put(0x2F, face)
        if press:
            frame(0x80, 0x80)
        for i in range(40):
            frame(0x80 if press and i < 10 else 0)
        return c.ram[0x7EC172 - 0x7E0000]

    def test_sword_l2_hits_switch_through_raised_pegs(self):
        self.assertEqual(self.cell_types(), {0x67})
        self.assertEqual(self.swing(432, 330, sword=2), 1)

    def test_sword_l1_cannot_reach(self):
        self.assertEqual(self.swing(432, 330, sword=1), 0)

    def test_controls_no_press_or_misaligned(self):
        self.assertEqual(self.swing(432, 330, sword=2, press=False), 0)
        self.assertEqual(self.swing(432, 360, sword=2), 0)

    def test_full_hp_beam_hits_from_corridor(self):
        self.assertEqual(self.swing(460, 330, sword=2, hearts=0x18), 1)

    def cell_types(self):
        return {self.up[y * 64 + x] for x in (52, 53) for y in range(40, 46)}


if __name__ == "__main__":
    unittest.main()
