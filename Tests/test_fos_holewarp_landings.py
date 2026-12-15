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
SHRINE_ROOM = 0x1D
# Landings on the CPU map after the S4 FoS fix ($02D 4 flank cells -> 0x01, $03D 0x05E blocks shifted +2 S).
POTS = {0x70, 0x71, 0x72, 0x73}   # liftable-pot attrs (Link cannot stand on them)
STAIRS_PASSABLE = {0x1D, 0x1E, 0x1F, 0x22, 0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x3D, 0x3E, 0x3F}
DOOR_PASSABLE = set(range(0x80, 0xB0))
FLOOR_2X2_BLOCKED = SOLID | PIT | POTS | {0x08, 0x28, 0x29, 0x2A, 0x2B, 0x2C, 0x2D, 0x2E, 0x2F} | set(range(0x10, 0x14)) | set(range(0x18, 0x1C)) | set(range(0xF0, 0x100))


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
        cls.shrine, _, _ = build_room(lib, rom, SHRINE_ROOM)
        cls.cells = fall_cells(cls.src)

    def test_header_pit_room_is_3d(self):
        self.assertEqual(self.hole, DST_ROOM)

    def test_there_are_fall_cells(self):
        self.assertGreater(len(self.cells), 100)

    def test_flank_cells_are_solid_curbs(self):
        """$02D NE stair-flank pockets (45/50, 13/14) are solid curbs (0x01), not pits."""
        for cx, cy in ((45, 13), (45, 14), (50, 13), (50, 14)):
            self.assertEqual(self.src[cy * 64 + cx], 0x01, f"$02D ({cx},{cy}) should be solid 0x01")

    def test_every_landing_is_on_floor(self):
        """All $02D fall-edge pit cells land cleanly on open floor in $03D (0/148 bad)."""
        bad = {c: landing_bad(self.dst, *c) for c in self.cells if landing_bad(self.dst, *c)}
        self.assertEqual(bad, {}, f"{len(bad)} fall cells land in solid/pit cells of ${DST_ROOM:03X}")

    def test_control_known_floor_landing_passes(self):
        """Unaffected control: mid-lane fall cells land clear on open floor."""
        self.assertTrue(self.cells)
        self.assertEqual(landing_bad(self.dst, *self.cells[0]), [])

    def test_01d_p5_shrine_chest_reachable_from_ne_stair(self):
        """$01D P5 South Shrine Chest (31,42) south face (31,44) and Boss Door (15,7) are bidirectionally reachable."""
        from collections import deque
        m = self.shrine
        def ok2x2(x, y):
            for dy in (0, 1):
                for dx in (0, 1):
                    t = m[(y + dy) * 64 + (x + dx)]
                    if t in FLOOR_2X2_BLOCKED and t not in STAIRS_PASSABLE and t not in DOOR_PASSABLE:
                        return False
            return True
        q = deque([(46, 9)])
        vis = {(46, 9)}
        while q:
            x, y = q.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < 63 and 0 <= ny < 63 and (nx, ny) not in vis and ok2x2(nx, ny):
                    vis.add((nx, ny))
                    q.append((nx, ny))
        self.assertIn((15, 7), vis, "$01D Boss Door approach (15,7) must stay reachable")
        self.assertIn((31, 44), vis, "$01D P5 Shrine Chest south face (31,44) must be reachable from NE stair")


if __name__ == "__main__":
    unittest.main()
