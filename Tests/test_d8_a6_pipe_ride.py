"""D8 $A6: the sky pipe carries Link SW->SE (sprite 0xB0) and SE->SW (sprite 0xB1).

Room $A6 has two pipe sprites that run the vanilla pipe code (Dungeons/sky_elevation.asm
SkyElev_D8Pipe_IsActiveRoomNear -> JML $1E8B11): 0xB0 (Oracle Sprite_SwitchTrack, z3ed
"RightPipe") at 16px (10,24) and 0xB1 (Oracle Sprite_Puffstool, z3ed "LeftPipe") at (20,24).
Vanilla states (usdasm bank_1E): Pipe_LocatePath, Pipe_FindEndPoint (needs type BE),
Pipe_Idle (grab on contact), Pipe_DragLink, Pipe_MoveLink (stops on BE), Pipe_Reset
(24-frame walk-out, then idle).

Evidence class: CPU (LakeSnes), NOT earned play.
  * Collision map: the REAL Underworld_LoadRoom (header, objects, Oracle hooks),
    Underworld_LoadCustomTileTypes ($0E942A, Oracle WallSel_LoadTileAttr) and
    Underworld_LoadAttributeTable run on the cart under test for $A6 and fill $7F2000.
  * Sprites: the REAL Underworld_ResetSprites ($09C114) loads the room's sprite list.
  * Each frame runs the REAL Link_Main ($078000: input, movement, tile collision) and the REAL
    Sprite_Main ($068328: timers, prep, Oracle dispatch, vanilla pipe states), in game order.
    The joypad byte $F0 is held toward the pipe for the walk-in.
  * Not modelled: NMI/PPU/DMA, camera registers, the rest of the dungeon module.
  * Fixture controls (RAM map edits in the harness, not ROM edits) show the checks can fail:
    mouths set to 02 stop the walk-in; pipe types removed make Pipe_LocatePath run away.

OOS_TEST_ROM / OOS_TEST_SYM name the compiled cart and symbols.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_webs_and_lilypads as W  # noqa: E402
from test_fortress_tingle_and_split_arena import CompiledHarness, ROM_PATH, SYM_PATH, load_symbols  # noqa: E402

ROOM = 0xA6
BASE_X, BASE_Y = (ROOM & 0x0F) * 0x200, (ROOM >> 4) * 0x200
LINK_MAIN = 0x078000
SPRITE_MAIN = 0x068328
UNDERWORLD_RESET_SPRITES = 0x09C114
LABELS = {"LoadDefaultTileTypes": 0x0E97D9, "Underworld_LoadRoom": 0x01873A,
          "Underworld_LoadCustomTileTypes": 0x0E942A, "Underworld_LoadAttributeTable": 0x01B8BF}
for _i, _n in enumerate(["Sprite_CheckActive", "Sprite_PrepOamCoord", "Sprite_OAM_AllocateDeferToPlayer",
                         "OAM_AllocateFromRegionB", "Sprite_Get_16_bit_Coords", "Sprite_PlayerCantPassThrough",
                         "Sprite_CheckDamageFromPlayer", "Sprite_GetTileAttr"]):
    LABELS[_n] = 0xFE8000 + _i
SOLID = {1, 2, 3, 4, 0x0B, 0x26, 0x27}       # StandardCollision / hookable handlers
PIT = {0x20} | set(range(0xB0, 0xBE))         # B0-BD use TileBehavior_Pit for Link
PAD_RIGHT, PAD_LEFT = 0x01, 0x02
FRAME_STEPS = 200_000                          # one frame measured at < 4k opcodes
LINK_Y = 376                                   # feet rows 48-49 (probe rows Y+8/+16/+23)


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
    return bytes(h.ram[b:b + 0x1000]), bytes(h.ram[b + 0x1000:b + 0x2000])


def probe_cells(x, y):
    """Cells Link's tile detection reads at top-left (x, y): cols X/X+8/X+15, rows Y+8/+16/+23."""
    cols = {((x + o) >> 3) & 0x3F for o in (0, 8, 15)}
    rows = {((y + o) >> 3) & 0x3F for o in (8, 16, 23)}
    return [(c, r) for r in sorted(rows) for c in sorted(cols)]


class Room:
    """One $A6 session: real map, real sprite load, real per-frame Link_Main + Sprite_Main."""

    def __init__(self, test, lib, rom, symbols, l0, l1, link_x):
        self.c = c = CompiledHarness(lib, rom, symbols, default_db=0)
        test.addCleanup(c.close)
        self.lib = lib
        c.ram[0x12000:0x13000] = l0
        c.ram[0x13000:0x14000] = l1
        c.put16(0xA0, ROOM)
        c.put16(0x048E, ROOM)
        c.put(0x1B, 1)
        c.put(0x10, 0x07)
        c.put(0xEE, 0)
        c.put16(0xEC, 0x01F8)          # tile-detect coordinate mask Underworld_LoadEntrance sets ($02:D9EB)
        c.put16(0xE2, BASE_X + (0x100 if link_x >= 0x100 else 0))   # camera on Link's quadrant
        c.put16(0xE8, BASE_Y + 0x100)
        self.set_link(link_x, LINK_Y)
        self.call_long(UNDERWORLD_RESET_SPRITES, 50_000)
        self.slot = {self.c.get(0x0E20 + s): s for s in range(16) if c.get(0x0DD0 + s)}

    def call_long(self, addr, limit=FRAME_STEPS):
        c, cpu = self.c, self.c.cpu
        cpu.mf = cpu.xf = True
        cpu.a = cpu.x = cpu.y = 0
        cpu.db = cpu.dp = 0
        cpu.k, cpu.pc = addr >> 16, addr & 0xFFFF
        c.ram[0x01FD:0x0200] = bytes([0xFD, 0xFF, 0x00])   # RTL to $00:FFFE
        cpu.sp = 0x01FC
        for _ in range(limit):
            if cpu.k == 0 and cpu.pc == 0xFFFE:
                return
            self.lib.cpu_runOpcode(c.p)
        raise TimeoutError(f"${addr:06X} did not return in {limit} opcodes (PC ${cpu.k:02X}:{cpu.pc:04X})")

    def frame(self, pad=0, limit=FRAME_STEPS):
        c = self.c
        c.put(0x1A, (c.get(0x1A) + 1) & 0xFF)
        c.put(0xF0, pad)
        c.put(0xF2, 0)
        c.put(0xF4, 0)
        c.put(0xF6, 0)
        self.call_long(LINK_MAIN, limit)
        self.call_long(SPRITE_MAIN, limit)

    def set_link(self, x, y):
        self.c.put16(0x22, BASE_X + x)
        self.c.put16(0x20, BASE_Y + y)

    def link(self):
        return self.c.get16(0x22) - BASE_X, self.c.get16(0x20) - BASE_Y

    def spr(self, sid):
        c, s = self.c, self.slot[sid]
        return ((c.get(0x0D30 + s) << 8 | c.get(0x0D10 + s)) - BASE_X,
                (c.get(0x0D20 + s) << 8 | c.get(0x0D00 + s)) - BASE_Y)

    def state(self, sid):
        return self.c.get(0x0DC0 + self.slot[sid])

    def tile(self, sid):
        return self.c.get(0x0E90 + self.slot[sid])

    def settle(self):
        """Let both sprites run LocatePath/FindEndPoint to their idle station."""
        for _ in range(120):
            self.frame()
            if self.state(0xB0) == 2 and self.state(0xB1) == 2:
                return
        raise AssertionError(f"pipes never idled: B0 {self.state(0xB0)} B1 {self.state(0xB1)}")

    def ride(self, rider, pad):
        """Hold `pad` until `rider` grabs Link; let go and run until the walk-out ends.

        Returns dict(grab=(x,y), station=(cell), out=(x,y), path=[link positions during reset]).
        """
        grab = None
        for _ in range(200):
            self.frame(pad)
            if self.state(rider) == 3:
                grab = self.link()
                break
        if grab is None:
            return {"grab": None, "link": self.link()}
        station, path = None, []
        for _ in range(600):
            before = self.state(rider)
            self.frame()
            st = self.state(rider)
            if before == 4 and st == 5:
                x, y = self.spr(rider)
                station = (x >> 3, y >> 3, self.tile(rider))
            if st == 5:
                path.append(self.link())
            if before == 5 and st == 2:
                return {"grab": grab, "station": station, "out": self.link(), "path": path}
        raise AssertionError(f"ride by {rider:#x} never finished (state {self.state(rider)})")


class D8A6PipeRideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.symbols = load_symbols(SYM_PATH)
        cls.l0, cls.l1 = real_room_maps(W.lakesnes_lib(), cls.rom, ROOM)

    def room(self, link_x, l0=None):
        return Room(self, self.lib, self.rom, self.symbols, self.l0 if l0 is None else l0, self.l1, link_x)

    def cell(self, x, y, m=None):
        return (self.l0 if m is None else m)[y * 64 + x]

    def assert_on_floor(self, x, y, what):
        cells = probe_cells(x, y)
        bad = [(c, r, self.cell(c, r)) for c, r in cells if self.cell(c, r) in SOLID | PIT]
        self.assertEqual(bad, [], f"{what}: Link at ({x},{y}) touches solid/pit cells")

    # ---- the game-built data ------------------------------------------------
    def test_game_built_map_has_both_stations_and_open_mouths(self):
        for x in (16, 45):
            for y in (48, 49):
                self.assertEqual(self.cell(x, y), 0xBE, f"station BE at ({x},{y})")
        for x in (15, 46):
            for y in (48, 49):
                self.assertEqual(self.cell(x, y), 0x00, f"mouth floor at ({x},{y})")
        pipe = sum(1 for v in self.l0 if 0xB0 <= v <= 0xBE)
        self.assertGreater(pipe, 80, "the lane between the stations carries pipe types B0-BE")

    def test_real_sprite_load_places_both_pipes(self):
        r = self.room(88)
        self.assertEqual(r.spr(0xB0), (160, 384))
        self.assertEqual(r.spr(0xB1), (320, 384))

    def test_pipes_locate_path_and_idle_at_opposite_stations(self):
        r = self.room(88)
        r.settle()
        # FindEndPoint checks the tile, flips direction on BE, then moves 1 px back.
        x, y = r.spr(0xB0)
        self.assertEqual((r.c.get(0x0DE0 + r.slot[0xB0]), (x - 1) >> 3, y >> 3), (3, 16, 48), "B0 found BE (16,48), faces east")
        self.assertEqual(self.cell(16, 48), 0xBE)
        x, y = r.spr(0xB1)
        self.assertEqual((r.c.get(0x0DE0 + r.slot[0xB1]), (x + 1) >> 3, y >> 3), (2, 45, 48), "B1 found BE (45,48), faces west")
        self.assertEqual(self.cell(45, 48), 0xBE)

    # ---- the rides ----------------------------------------------------------
    def check_ride(self, r, rider, other, pad, mouth_x, station, out_side):
        res = r.ride(rider, pad)
        self.assertIsNotNone(res["grab"], f"walk-in: Link never reached {rider:#x} (stopped at {res.get('link')})")
        gx, gy = res["grab"]
        self.assertIn(mouth_x, {c for c, _ in probe_cells(gx, gy)}, "Link's probe reached the mouth column")
        self.assert_on_floor(gx, gy, "grab point")
        sx, sy, st = res["station"]
        self.assertEqual((sx, st), station, "MoveLink stopped on the far BE")
        self.assertIn(sy, (48, 49), "far station rows 48-49")
        far_mouth = station[0] + out_side
        self.assertEqual({self.cell(far_mouth, 48), self.cell(far_mouth, 49)}, {0x00}, "far mouth is floor")
        crossed = [p for p in res["path"] if far_mouth in {c for c, _ in probe_cells(*p)}]
        self.assertTrue(crossed, f"walk-out crossed the far mouth column x{far_mouth}")
        ox, oy = res["out"]
        self.assertTrue(ox >= (far_mouth + 1) * 8 if out_side > 0 else ox + 15 < far_mouth * 8,
                        f"walk-out ended past the far mouth, Link at ({ox},{oy})")
        self.assert_on_floor(ox, oy, "walk-out end")
        for _ in range(90):
            r.frame()
            self.assertNotIn(r.state(rider), (3, 4, 5), "rider re-grabbed Link")
            self.assertNotIn(r.state(other), (3, 4, 5), "idle pipe at the far mouth grabbed Link")
        self.assertEqual(r.link(), (ox, oy), "Link stands still after the walk-out (no pit drag)")
        self.assertEqual(r.c.get(0x02E4), 0, "player control returned")
        self.assertEqual(r.c.get(0x5D), 0, "Link in default state (not falling)")
        return res

    def test_ride_sw_to_se_on_b0(self):
        r = self.room(88)
        self.assert_on_floor(88, LINK_Y, "start")
        r.settle()
        res = self.check_ride(r, 0xB0, 0xB1, PAD_RIGHT, 15, (45, 0xBE), +1)
        print(f"\nB0 SW->SE: grab {res['grab']} station {res['station'][:2]} out {res['out']}")

    def test_ride_se_to_sw_on_b1(self):
        r = self.room(400)
        self.assert_on_floor(400, LINK_Y, "start")
        r.settle()
        res = self.check_ride(r, 0xB1, 0xB0, PAD_LEFT, 46, (16, 0xBE), -1)
        print(f"\nB1 SE->SW: grab {res['grab']} station {res['station'][:2]} out {res['out']}")

    def test_round_trip_sw_se_sw(self):
        r = self.room(88)
        r.settle()
        first = r.ride(0xB0, PAD_RIGHT)
        self.assertEqual((first["station"][0], first["station"][2]), (45, 0xBE))
        # Both pipes now rest at the east station; walking back west into the mouth must ride home.
        back = None
        for _ in range(200):
            r.frame(PAD_LEFT)
            if 3 in (r.state(0xB0), r.state(0xB1)):
                back = 0xB0 if r.state(0xB0) == 3 else 0xB1
                break
        self.assertIsNotNone(back, f"return walk-in failed, Link at {r.link()}")
        for _ in range(600):
            r.frame()
            if r.state(back) == 2 and r.c.get(0x02E4) == 0:
                break
        ox, oy = r.link()
        self.assertLess(ox + 15, 15 * 8, f"returned past the west mouth, Link at ({ox},{oy})")
        self.assert_on_floor(ox, oy, "round-trip end")

    # ---- fixture controls: the checks can fail ------------------------------
    def test_control_sealed_mouths_stop_the_walk_in(self):
        m = bytearray(self.l0)
        for x in (15, 46):
            for y in (48, 49):
                m[y * 64 + x] = 0x02
        r = self.room(88, l0=bytes(m))
        r.settle()
        res = r.ride(0xB0, PAD_RIGHT)
        self.assertIsNone(res["grab"], "with 02 mouths Link must not reach the pipe")
        self.assertLessEqual(res["link"][0], 104, "Link stops at the 02 mouth")

    def test_control_without_pipe_types_locate_path_runs_away(self):
        m = bytes(0x01 if 0xB0 <= v <= 0xBE else v for v in self.l0)
        r = self.room(88, l0=m)
        r.frame()                      # SpriteModule_Initialize (prep) frame
        with self.assertRaises(TimeoutError):
            r.frame(limit=60_000)


if __name__ == "__main__":
    unittest.main()
