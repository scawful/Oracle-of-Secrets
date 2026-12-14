"""D1 $09: a pit fall from $3A must not land Link inside solid cells (tester F-WALL).

A pit in room $3A drops Link into $09 at the same room position; part of $09 is solid there
(platform walls, south cliff). The $079578 hook (Dungeons/room_state.asm,
D1FallLanding_Rescue) moves the landing point to the nearest tile-aligned 2x2 of floor.

Evidence class: CPU (LakeSnes), NOT earned play.
  * The collision maps are what the game builds: the REAL vanilla Underworld_LoadRoom,
    Underworld_LoadCustomTileTypes (Oracle hook) and Underworld_LoadAttributeTable run on the
    cart under test for room $09 and fill $7F2000 (BG1, $EE=0) and $7F3000 (BG2, $EE!=0).
  * The hook is exercised in place: execution starts at $07:9578 and runs to $07:957C, so the
    fixed cart goes through JSL D1FallLanding_Rescue and a cart without the hook runs the vanilla
    LDA $51 : STA $20.  The control (same cart, hook bytes put back to vanilla) must FAIL the
    "moved to floor" tests.
  * Link's collision probes (usdasm bank_07 TileDetect_Movement_* / TileDetection_Execute_underworld):
    columns X+0/+8/+15, rows Y+8/+16/+23; map $7F2000 when $EE=0 else $7F3000, index row*64+col.

OOS_TEST_ROM / OOS_TEST_SYM name the compiled cart and symbols.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_webs_and_lilypads as W  # noqa: E402
from test_fortress_tingle_and_split_arena import CompiledHarness, ROM_PATH, SYM_PATH, load_symbols  # noqa: E402

HOOK_PC = 0x039578      # LoROM $07:9578
HOOK_SNES = 0x079578
AFTER_HOOK = 0x07957C
SOLID = {1, 2, 3, 4, 0x0B, 0x26, 0x27}   # StandardCollision / Hookshottables handlers ($07D7D8 vectors)
STUBS = ["Sprite_CheckActive", "Sprite_PrepOamCoord", "Sprite_OAM_AllocateDeferToPlayer",
         "OAM_AllocateFromRegionB", "Sprite_Get_16_bit_Coords", "Sprite_PlayerCantPassThrough",
         "Sprite_CheckDamageFromPlayer", "Sprite_GetTileAttr"]
LABELS = {"LoadDefaultTileTypes": 0x0E97D9, "Underworld_LoadRoom": 0x01873A,
          "Underworld_LoadCustomTileTypes": 0x0E942A, "Underworld_LoadAttributeTable": 0x01B8BF}
for _i, _n in enumerate(STUBS):
    LABELS[_n] = 0xFE8000 + _i
L0, L1 = 0x7F2000, 0x7F3000
STEP_BOUND = 10000      # real-room worst measured 7.2k opcodes (about one frame); no-floor worst 14.8k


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
    b = L0 - 0x7E0000
    return bytes(h.ram[b:b + 0x1000]), bytes(h.ram[b + 0x1000:b + 0x2000])


def probe_cells(x, y):
    """Cells Link's tile detection reads at top-left (x, y): cols X..X+15, rows Y+8..Y+23."""
    cols = {((x + o) >> 3) & 0x3F for o in (0, 8, 15)}
    rows = {((y + o) >> 3) & 0x3F for o in (8, 16, 23)}
    return [(c, r) for r in sorted(rows) for c in sorted(cols)]


class D1FallLandingRescueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.symbols = load_symbols(SYM_PATH)
        cls.l0, cls.l1 = real_room_maps(W.lakesnes_lib(), cls.rom, 0x09)
        cls.control_rom = bytearray(cls.rom)
        cls.control_rom[HOOK_PC:HOOK_PC + 4] = bytes([0xA5, 0x51, 0x85, 0x20])   # vanilla LDA $51 : STA $20

    def run_landing(self, rom, x, y, layer=0, room=0x09, l0=None, l1=None, base_x=0x1200, base_y=0):
        """Run the landing point through $079578..$07957C. Returns (x, y, opcodes)."""
        h = CompiledHarness(self.lib, bytes(rom), self.symbols, default_db=0)
        self.addCleanup(h.close)
        for i, v in enumerate(l0 if l0 is not None else self.l0):
            h.put(L0 + i, v)
        for i, v in enumerate(l1 if l1 is not None else self.l1):
            h.put(L1 + i, v)
        h.put16(0xA0, room)
        h.put(0xEE, layer)
        h.put16(0x22, base_x | x)
        h.put16(0x51, base_y | y)
        h.put16(0x20, 0x0010)
        for i in range(0x00, 0x1A, 2):
            h.put16(i, 0xA500 + i)
        cpu = h.cpu
        cpu.mf, cpu.xf, cpu.dp, cpu.db, cpu.sp = False, True, 0, 0x07, 0x01FF
        cpu.a = cpu.x = cpu.y = 0
        cpu.k, cpu.pc = 0x07, 0x9578
        steps = 0
        while ((cpu.k << 16) | cpu.pc) != AFTER_HOOK:
            h.lib.cpu_runOpcode(h.p)
            steps += 1
            self.assertLess(steps, 600000, "landing hook did not return")
        self.assertEqual(h.get16(0x20), h.get16(0x51), "$20 must receive the (possibly moved) target Y")
        self.assertEqual(h.get16(0x22) & 0xFE00, base_x, "must stay in the same 512-px column")
        self.assertEqual((cpu.mf, cpu.xf), (False, True), "M16/X8 at the vanilla continuation")
        self.assertEqual(cpu.sp, 0x01FF, "stack balanced")
        for i in range(0x00, 0x1A, 2):
            self.assertEqual(h.get16(i), 0xA500 + i, f"scratch ${i:02X} not preserved")
        return h.get16(0x22) & 0x1FF, h.get16(0x51) & 0x1FF, steps

    def blocked(self, m, x, y):
        return [(c, r) for c, r in probe_cells(x, y) if m[r * 64 + c] in SOLID]

    # ---- the real data -------------------------------------------------
    def test_real_room_map_is_the_game_built_one(self):
        self.assertGreater(sum(1 for v in self.l0 if v in SOLID), 500, "real $09 BG1 map has its walls")
        self.assertGreater(sum(1 for v in self.l0 if v == 0), 2000)
        self.assertEqual(set(self.l1), {0x1C}, "real $09 lower map is all overlay-mask $1C (no solid)")

    def test_hook_site_is_the_jsl(self):
        self.assertEqual(self.rom[HOOK_PC], 0x22, "JSL not present at $079578")

    # ---- tester landing points -----------------------------------------
    def test_tester_case1_wall_landing_is_rescued_to_floor(self):
        x, y = 4800 & 0x1FF, 112
        self.assertTrue(self.blocked(self.l0, x, y), "premise: (4800,112) is inside solid $09 cells")
        nx, ny, _ = self.run_landing(self.rom, x, y)
        self.assertEqual(self.blocked(self.l0, nx, ny), [], f"moved to ({nx},{ny}) still touches solid")
        self.assertTrue(all(self.l0[r * 64 + c] == 0 for c, r in probe_cells(nx, ny)), "landing cells are floor $00")
        self.assertEqual((nx % 8, (ny + 8) % 8), (0, 0), "tile aligned")

    def test_tester_case2_point_is_floor_in_the_type_map_and_untouched(self):
        x, y = 4816 & 0x1FF, 208
        self.assertEqual(self.blocked(self.l0, x, y), [], "premise: BG1 type map has no solid here")
        self.assertEqual(self.run_landing(self.rom, x, y)[:2], (x, y))

    def test_clean_floor_control_is_unchanged(self):
        x, y = 36 * 8, 28 * 8
        self.assertEqual(self.blocked(self.l0, x, y), [])
        self.assertEqual(self.run_landing(self.rom, x, y)[:2], (x, y))

    def test_other_rooms_untouched(self):
        x, y = 4800 & 0x1FF, 112
        self.assertEqual(self.run_landing(self.rom, x, y, room=0x3A)[:2], (x, y))

    # ---- layers --------------------------------------------------------
    def test_lower_layer_real_map_has_no_solid_so_no_move(self):
        x, y = 4800 & 0x1FF, 112
        self.assertEqual(self.run_landing(self.rom, x, y, layer=1)[:2], (x, y))

    def test_lower_layer_landing_reads_7f3000_not_7f2000(self):
        x, y = 4800 & 0x1FF, 112
        # fixture: BG2 map = the real BG1 shape, BG1 map all floor -> only $EE=1 must move Link
        nx, ny, _ = self.run_landing(self.rom, x, y, layer=1, l0=bytes(0x1000), l1=self.l0)
        self.assertEqual(self.blocked(self.l0, nx, ny), [])
        self.assertNotEqual((nx, ny), (x, y))
        self.assertEqual(self.run_landing(self.rom, x, y, layer=0, l0=bytes(0x1000), l1=self.l0)[:2], (x, y))

    # ---- search cost ---------------------------------------------------
    def test_every_solid_landing_in_the_real_room_is_rescued_within_the_step_bound(self):
        worst, n = 0, 0
        for X in range(0, 512 - 16, 12):
            for Y in range(0, 512 - 24, 12):
                if not self.blocked(self.l0, X, Y):
                    continue
                nx, ny, steps = self.run_landing(self.rom, X, Y)
                n += 1
                worst = max(worst, steps)
                self.assertEqual(self.blocked(self.l0, nx, ny), [], f"({X},{Y}) -> ({nx},{ny}) still solid")
        self.assertGreater(n, 400)
        self.assertLess(worst, STEP_BOUND, f"worst search {worst} opcodes")
        print(f"\nswept {n} solid landings, worst {worst} opcodes")

    def test_farthest_real_floor_is_found(self):
        x, y = 36, 44          # 5 rings from the nearest floor 2x2 (python reference sweep)
        self.assertTrue(self.blocked(self.l0, x, y))
        nx, ny, steps = self.run_landing(self.rom, x, y)
        self.assertEqual(self.blocked(self.l0, nx, ny), [])
        print(f"\nfarthest point: {steps} opcodes")

    def test_no_floor_search_is_bounded_and_leaves_position(self):
        full = bytes([1]) * 0x1000
        x, y, steps = self.run_landing(self.rom, 80, 80, l0=full)
        self.assertEqual((x, y), (80, 80))
        self.assertLess(steps, 16000, f"no-floor search {steps} opcodes")
        print(f"\nno-floor worst: {steps} opcodes")

    # ---- control: same cart without the hook ----------------------------
    def test_control_without_hook_leaves_link_in_the_wall(self):
        x, y = 4800 & 0x1FF, 112
        nx, ny, _ = self.run_landing(self.control_rom, x, y)
        self.assertEqual((nx, ny), (x, y))
        self.assertTrue(self.blocked(self.l0, nx, ny), "control: Link is inside solid cells")


if __name__ == "__main__":
    unittest.main()
