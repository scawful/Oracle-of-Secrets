"""FoS $02D pit holewarp -> $03D landings, checked on the CPU-built collision maps.

Vanilla fall (usdasm bank_07 DetermineConsequencesOfFalling @ $079427, HandleUnderworldLandingFromPit
@ $079520): $A0 := $7EC000 (the pit room from the room header), Underworld_AdjustCameraArbitrary
shifts the camera by the room-grid delta, and Link keeps his room-local X/Y ($22/$20; $51 = Y is the
touchdown row). So Link lands at the SAME local coordinates he fell from.

Method: the REAL Underworld_LoadRoom + LoadCustomTileTypes + LoadAttributeTable build both maps on the
cart under test (not z3ed's vanilla tile tables). A fall point is every $02D pit cell (type 0x20) that is
4-adjacent to non-solid, non-pit floor (where Link walks off); Link's top-left is placed so the centre
probe cell (X+8, Y+16) is that pit cell. The landing passes when all probe cells (cols X/X+8/X+15,
rows Y+8/+16/+23) in $03D are neither SOLID nor PIT.

Evidence class: CPU map + vanilla fall rules, NOT earned play. The exact pixel Link falls from varies a
few px with approach; this tests one canonical point per edge cell.
Run with OOS_TEST_ROM / OOS_TEST_SYM naming the compiled cart (skips otherwise).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_webs_and_lilypads as W  # noqa: E402
from test_fortress_tingle_and_split_arena import CompiledHarness, ROM_PATH, SYM_PATH  # noqa: E402
from test_d8_a6_pipe_ride import LABELS, SOLID, PIT, probe_cells  # noqa: E402

SRC_ROOM, DST_ROOM = 0x2D, 0x3D
# Landings on the CPU map of the Justin-approved #203 rework (live 966a2c77), see RESULT.md (c).
POTS = {0x70, 0x71, 0x72, 0x73}   # liftable-pot attrs (Link cannot stand on them)
KNOWN_BAD_FALL_CELLS = {(45, 13), (45, 14), (50, 13), (50, 14), (22, 33), (23, 33), (24, 33)}


def build_room(lib, rom, room):
    """Return (layer0, layer1, holewarp_room) for `room` built by the real game code."""
    h = W.Harness(lib, rom, dict(LABELS))
    h.reset_ram()
    for i in range(0x120):
        h.put(0x7EFB40 + i, 0xFF)
    h.put16(0xA0, room)
    h.call("LoadDefaultTileTypes", long=True)
    h.call("Underworld_LoadRoom", long=True, limit=3_000_000)
    h.call("Underworld_LoadCustomTileTypes", long=True, limit=3_000_000)
    h.call("Underworld_LoadAttributeTable", long=True, limit=3_000_000)
    b = 0x7F2000 - 0x7E0000
    return bytes(h.ram[b:b + 0x1000]), bytes(h.ram[b + 0x1000:b + 0x2000]), h.ram[0x7EC000 - 0x7E0000]


def fall_cells(src):
    out = []
    for cy in range(64):
        for cx in range(64):
            if src[cy * 64 + cx] != 0x20:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = cx + dx, cy + dy
                n = src[ny * 64 + nx] if 0 <= nx < 64 and 0 <= ny < 64 else 1
                if n not in SOLID | PIT:
                    out.append((cx, cy))
                    break
    return out


def landing_bad(dst, cx, cy):
    x, y = cx * 8 - 8, cy * 8 - 16
    return [(c, r, dst[r * 64 + c]) for c, r in probe_cells(x, y) if dst[r * 64 + c] in SOLID | PIT | POTS]


class FosHolewarpLandings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        lib = W.lakesnes_lib()
        if lib is None or CompiledHarness.get_lib() is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        rom = ROM_PATH.read_bytes()
        cls.src, _, cls.hole = build_room(lib, rom, SRC_ROOM)
        cls.dst, _, _ = build_room(lib, rom, DST_ROOM)
        cls.cells = fall_cells(cls.src)

    def test_header_pit_room_is_3d(self):
        self.assertEqual(self.hole, DST_ROOM)

    def test_there_are_fall_cells(self):
        self.assertGreater(len(self.cells), 100)

    def test_bad_landings_are_exactly_the_known_set(self):
        """Pins today's CPU result so a change in either room is noticed."""
        bad = {c for c in self.cells if landing_bad(self.dst, *c)}
        self.assertEqual(bad, KNOWN_BAD_FALL_CELLS)

    @unittest.expectedFailure
    def test_every_landing_is_on_floor(self):
        """Fails until the packet in RESULT.md (c) lands; then remove expectedFailure and the known set."""
        bad = {c: landing_bad(self.dst, *c) for c in self.cells if landing_bad(self.dst, *c)}
        self.assertEqual(bad, {}, f"{len(bad)} fall cells land in solid/pit cells of ${DST_ROOM:03X}")

    def test_control_known_floor_landing_passes(self):
        """Unaffected control: a mid-lane fall cell lands clear first non-listed fall cell."""
        good = [c for c in self.cells if c not in KNOWN_BAD_FALL_CELLS]
        self.assertTrue(good)
        self.assertEqual(landing_bad(self.dst, *good[0]), [])


if __name__ == "__main__":
    unittest.main()
