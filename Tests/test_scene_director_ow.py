"""Offline tests for the overworld router (scene_director/ow_pathfind.py) and ow_walk_to parsing."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "Agents"))

from scene_director import ow_pathfind as owp  # noqa: E402
from scene_director.scenefile import SceneError, parse_scene  # noqa: E402

# Large area $33 (Loom Beach) and $23 (Wayward Village): AreaSizeCheck values.
LARGE_33 = owp.AreaFrame(v0708=3072, v070A=0x3F0, v070C=1536 >> 3, v070E=0x7E)
SMALL_00 = owp.AreaFrame(v0708=0, v070A=0x1F0, v070C=0, v070E=0x3E)


class TextTiles(owp.TileRouter):
    """8 px cells from text rows: '#' solid ($01), '.' ground ($00), 'D' door ($80)."""

    def __init__(self, rows, origin=(0, 0), probes=owp.BODY_PROBES):
        super().__init__(probes)
        self.rows, self.origin = rows, origin

    def attr(self, px, py):
        c, r = (px - self.origin[0]) // 8, (py - self.origin[1]) // 8
        if 0 <= r < len(self.rows) and 0 <= c < len(self.rows[r]):
            return {"#": 0x01, ".": 0x00, "D": 0x80}[self.rows[r][c]]
        return 0x01

    def bounds(self):
        return (self.origin[0], self.origin[1] - 8,
                self.origin[0] + len(self.rows[0]) * 8 - 16, self.origin[1] + len(self.rows) * 8 - 24)


def open_field(width=32, height=32):
    return ["." * width for _ in range(height)]


def assert_clear(test, tiles, points):
    for a, b in zip(points, points[1:]):
        test.assertTrue(tiles.clear_line(a, b), f"leg {a} -> {b} crosses a solid tile")


class Geometry(unittest.TestCase):
    def test_lorom_pc(self):
        self.assertEqual(owp.lorom_pc(0x008000), 0)
        self.assertEqual(owp.lorom_pc(0x5180D9), 0x51 * 0x8000 + 0xD9)
        self.assertEqual(owp.lorom_pc(0xD180D9), owp.lorom_pc(0x5180D9))

    def test_area_origin_matches_campaign_atlas_formula(self):
        self.assertEqual(owp.area_origin(0x33), (1536, 3072))
        self.assertEqual(owp.area_origin(0x23), (1536, 2048))
        self.assertEqual(owp.area_origin(0x63), owp.area_origin(0x23))  # dark world shares geometry
        try:
            sys.path.insert(0, str(REPO / "Scripts" / "QA"))
            from campaign_atlas import overworld_origin
        except Exception as error:  # pragma: no cover - optional heavy imports
            self.skipTest(f"campaign_atlas unavailable: {error}")
        for area in (0x00, 0x07, 0x23, 0x33, 0x3F, 0x45, 0x80):
            self.assertEqual(owp.area_origin(area), overworld_origin(area))

    def test_area_frame_sizes(self):
        self.assertEqual(LARGE_33.origin, (1536, 3072))
        self.assertEqual(LARGE_33.size, (1024, 1024))
        self.assertEqual(SMALL_00.size, (512, 512))
        wide = owp.AreaFrame(0, 0x1F0, 0, 0x7E)
        tall = owp.AreaFrame(0, 0x3F0, 0, 0x3E)
        self.assertEqual((wide.size, tall.size), ((1024, 512), (512, 1024)))
        self.assertEqual(LARGE_33.link_bounds(), (1536, 3064, 2544, 4072))

    def test_exit_side(self):
        wayward_plaza = (1536 + 380, 2048 + 450)
        self.assertEqual(LARGE_33.exit_side(*wayward_plaza), "up")
        self.assertIsNone(LARGE_33.exit_side(1976, 3448))
        self.assertEqual(LARGE_33.exit_side(1400, 3500), "left")
        self.assertEqual(LARGE_33.exit_side(2600, 3500), "right")
        self.assertEqual(LARGE_33.exit_side(2000, 4200), "down")
        # Diagonal target: the axis that is further out wins.
        self.assertEqual(LARGE_33.exit_side(1500, 2000), "up")

    def test_dpad_toward(self):
        self.assertEqual(owp.dpad_toward((100, 100), (100, 100)), ("", 0))
        self.assertEqual(owp.dpad_toward((100, 100), (101, 99)), ("", 0))
        self.assertEqual(owp.dpad_toward((100, 100), (140, 100)), ("Right", 4))
        self.assertEqual(owp.dpad_toward((100, 100), (60, 40)), ("Up,Left", 4))
        self.assertEqual(owp.dpad_toward((100, 100), (103, 100)), ("Right", 1))
        self.assertEqual(owp.dpad_toward((100, 100), (100, 97)), ("Up", 1))

    def test_octilinear_is_diagonal_then_straight(self):
        pts = list(owp.octilinear((0, 0), (10, 4)))
        self.assertEqual(pts[0], (0, 0))
        self.assertEqual(pts[-1], (10, 4))
        self.assertIn((4, 4), pts)
        self.assertTrue(all(y == 4 for x, y in pts if x >= 4))


class LiveAttr(unittest.TestCase):
    """OverworldTiles.attr over a synthetic ROM, same pointer chain as the game."""

    MAP16_SNES, WAYWARD_SNES = 0x3D8000, 0x68F83E

    def tables(self):
        return owp.TileTables(map16=owp.lorom_pc(self.MAP16_SNES), types=owp.lorom_pc(owp.OVERWORLD_TILE_TYPES),
                              area_types={0x23: owp.lorom_pc(self.WAYWARD_SNES)})

    def make(self, frame, m16_at, tile16_words, types, area=0x33, wayward=None):
        rom = bytearray(owp.lorom_pc(0x68FFFF) + 1)
        for m, words in tile16_words.items():
            for i, word in enumerate(words):
                o = owp.lorom_pc(self.MAP16_SNES) + (m * 4 + i) * 2
                rom[o:o + 2] = word.to_bytes(2, "little")
        for tile8, attr in types.items():
            rom[owp.lorom_pc(owp.OVERWORLD_TILE_TYPES) + tile8] = attr
        for tile8, attr in (wayward or {}).items():
            rom[owp.lorom_pc(self.WAYWARD_SNES) + tile8] = attr
        buf = bytearray(0x2000)
        for off, m in m16_at.items():
            buf[off:off + 2] = m.to_bytes(2, "little")
        return owp.OverworldTiles(bytes(rom), bytes(buf), frame, self.tables(), area)

    def test_attr_walks_map16_tile16_tile8(self):
        # Map16 #5 at large-area row 2, column 3 (offset (2 * 64 + 3) * 2): Tile8 ids
        # 0x10 TL, 0x11 TR, 0x12 BL, 0x13 BR (with flip bits above bit 9 ignored).
        off = (2 * 64 + 3) * 2
        tiles = self.make(LARGE_33, {off: 5}, {5: [0x10, 0x11 | 0x4000, 0x12, 0x13]},
                          {0x10: 0x00, 0x11: 0x09, 0x12: 0x48, 0x13: 0x01})
        x, y = 1536 + 3 * 16, 3072 + 2 * 16
        self.assertEqual(tiles.attr(x, y), 0x00)
        self.assertEqual(tiles.attr(x + 8, y), 0x09)
        self.assertEqual(tiles.attr(x + 3, y + 12), 0x48)
        self.assertEqual(tiles.attr(x + 15, y + 15), 0x01)
        self.assertEqual(tiles.frame, LARGE_33)

    def test_wayward_area_uses_its_own_type_table(self):
        frame_23 = owp.AreaFrame(v0708=2048, v070A=0x3F0, v070C=1536 >> 3, v070E=0x7E)
        common = dict(m16_at={0: 7}, tile16_words={7: [0x20, 0x20, 0x20, 0x20]}, types={0x20: 0x01},
                      wayward={0x20: 0x00})
        self.assertEqual(self.make(frame_23, area=0x23, **common).attr(1536, 2048), 0x00)
        self.assertEqual(self.make(frame_23, area=0x2B, **common).attr(1536, 2048), 0x01)

    def test_swamp_bog_tile_is_deep_water(self):
        frame = owp.AreaFrame(v0708=2560, v070A=0x1F0, v070C=3072 >> 3, v070E=0x3E)
        words = {9: [0x153, 0x153, 0x153, 0x153]}
        self.assertEqual(self.make(frame, {0: 9}, words, {0x153: 0x02}, area=0x2E).attr(3072, 2560), 0x08)
        self.assertEqual(self.make(frame, {0: 9}, words, {0x153: 0x02}, area=0x2F).attr(3072, 2560), 0x02)
        self.assertEqual(self.make(frame, {0: 9}, words, {}, area=0x2D).attr(3072, 2560),
                         0x00)  # elsewhere $153 reads the type table

    def test_rejects_other_worlds_and_short_buffer(self):
        with self.assertRaises(owp.NoRouteError):
            self.make(LARGE_33, {}, {}, {}, area=0x73)
        with self.assertRaises(ValueError):
            owp.OverworldTiles(b"\0" * 0x300000, b"\0" * 0x100, LARGE_33, self.tables(), 0x33)

    def test_tables_from_symbols(self):
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "oos.sfc"
            rom.write_bytes(b"")
            with self.assertRaises(owp.NoRouteError):
                owp.TileTables.for_rom(rom)
            rom.with_suffix(".sym").write_text("; wla\n[labels]\n3D:8000 Oracle_Map16Definitions\n"
                                               "68:F83E Oracle_WaywardTileTypes\n68:FA3E Oracle_WaywardTileTypesEnd\n")
            self.assertEqual(owp.TileTables.for_rom(rom), self.tables())
            rom.with_suffix(".sym").write_text("68:F83E Oracle_WaywardTileTypes\n")
            with self.assertRaises(owp.NoRouteError):
                owp.TileTables.for_rom(rom)


class Routing(unittest.TestCase):
    def test_wall_with_gap(self):
        rows = open_field()
        rows[12] = "#" * 20 + "...." + "#" * 8  # gap at columns 20-23
        tiles = TextTiles(rows)
        path = tiles.route((16, 180), (16, 20), tiles.bounds(), nearest=False, log=None)
        self.assertEqual(path[-1], (16, 20))
        self.assertTrue(any(160 <= x <= 176 for x, y in path), path)
        self.assertTrue(all(tiles.fits(*p) for p in path[1:]))
        smooth = tiles.smooth(path)
        self.assertLess(len(smooth), len(path))
        assert_clear(self, tiles, smooth)

    def test_door_tiles_are_solid(self):
        rows = open_field()
        rows[12] = "#" * 14 + "DD" + "#" * 16  # the only opening is a door
        tiles = TextTiles(rows)
        self.assertIsNone(tiles.route((112, 180), (112, 20), tiles.bounds(), nearest=False, log=None))

    def test_unreachable_goal_nearest(self):
        rows = open_field()
        rows[12] = "#" * 32
        tiles = TextTiles(rows)
        path = tiles.route((16, 180), (16, 20), tiles.bounds(), nearest=True, log=None)
        self.assertGreater(path[-1][1], 80)

    def test_route_to_edge_prefers_gap_toward_goal(self):
        rows = open_field()
        rows[0] = "...." + "#" * 20 + ".." + "#" * 6  # top edge gaps: cols 0-3, and 24-25 (one body wide)
        tiles = TextTiles(rows)
        bounds = tiles.bounds()
        off_map_goal = (200, -300)
        path = tiles.route_to_edge((100, 180), "up", off_map_goal, bounds)
        end = path[-1]
        self.assertLessEqual(end[1], bounds[1] + owp.STEP)
        self.assertTrue(190 <= end[0] + 8 <= 224, end)
        # Close the right gap: the left one is used instead.
        box = owp.edge_box(bounds, "up", end)
        path = tiles.route_to_edge((100, 180), "up", off_map_goal, bounds, blocked=(box,))
        self.assertLess(path[-1][0], 32)

    def test_route_to_edge_none_when_sealed(self):
        rows = open_field()
        rows[0] = "#" * 32
        rows[1] = "#" * 32
        tiles = TextTiles(rows)
        self.assertIsNone(tiles.route_to_edge((100, 180), "up", (100, -300), tiles.bounds()))

    def test_edge_box_closes_only_outer_rows(self):
        tiles = TextTiles(open_field())
        x0, y0, x1, y1 = tiles.bounds()
        up = owp.edge_box(tiles.bounds(), "up", (100, y0))
        self.assertTrue(owp.box_hits(100, y0, [up]) and owp.box_hits(100, y0 + 4, [up]))
        self.assertFalse(owp.box_hits(100, y0 + 8, [up]))
        self.assertFalse(owp.box_hits(130, y0, [up]))
        down = owp.edge_box(tiles.bounds(), "down", (100, y1))
        self.assertTrue(owp.box_hits(100, y1, [down]) and owp.box_hits(100, y1 - 4, [down]))
        self.assertFalse(owp.box_hits(100, y1 - 8, [down]))
        left = owp.edge_box(tiles.bounds(), "left", (x0, 100))
        self.assertTrue(owp.box_hits(x0 + 4, 100, [left]))
        self.assertFalse(owp.box_hits(x0 + 8, 100, [left]))
        right = owp.edge_box(tiles.bounds(), "right", (x1, 100))
        self.assertTrue(owp.box_hits(x1 - 4, 100, [right]))
        self.assertFalse(owp.box_hits(x1 - 8, 100, [right]))

    def test_stall_box_forces_detour(self):
        tiles = TextTiles(open_field())
        start, goal = (40, 100), (200, 100)
        straight = tiles.route(start, goal, tiles.bounds(), log=None)
        self.assertEqual(straight, [start, (104, 100), (168, 100), goal])
        box = owp.blocking_box((100, 100), goal)
        detour = tiles.route((100, 100), goal, tiles.bounds(), blocked=(box,), log=None)
        self.assertEqual(detour[-1], goal)
        self.assertTrue(all(not owp.box_hits(x, y, [box]) for x, y in detour[1:]))

    def test_start_on_door_seeds_nearby(self):
        rows = open_field()
        rows[20] = "#" * 10 + "DD" + "#" * 20
        rows[21] = "#" * 10 + "DD" + "#" * 20
        tiles = TextTiles(rows)
        start = (80, 150)  # body over the door rows
        self.assertFalse(tiles.fits(*start))
        path = tiles.route(start, (80, 60), tiles.bounds(), nearest=False, log=None)
        self.assertEqual(path[-1], (80, 60))

    def test_body_probes_catch_a_mid_body_post(self):
        rows = open_field()
        rows[3] = "." * 5 + "#" + "." * 26  # one 8 px post at x 40..47, y 24..31
        corners = TextTiles(rows, probes=owp.CORNER_PROBES)
        body = TextTiles(rows, probes=owp.BODY_PROBES)
        # Link at (36, 12): probes x 37/44/50, y 21/28/34. The post lies between the
        # corner probes, so only the midpoint probe (44, 28) sees it.
        self.assertTrue(corners.fits(36, 12))
        self.assertFalse(body.fits(36, 12))

    def test_smooth_keeps_corner_around_wall(self):
        rows = open_field()
        for r in range(4, 28):
            rows[r] = "." * 14 + "####" + "." * 14
        tiles = TextTiles(rows)
        path = tiles.route((40, 200), (200, 200), tiles.bounds(), nearest=False, log=None)
        smooth = tiles.smooth(path)
        self.assertEqual(smooth[-1], (200, 200))
        self.assertGreaterEqual(len(smooth), 3)
        assert_clear(self, tiles, smooth)


class SceneParsing(unittest.TestCase):
    def parse(self, step):
        data = {"scene": "ow", "steps": [{"load": {"srm": "x.srm"}}, step]}
        return parse_scene(data, Path(tempfile.gettempdir()) / "ow.json").steps[1]

    def test_defaults(self):
        step = self.parse({"ow_walk_to": {"x": 380, "y": 450, "area": "0x23"}})
        self.assertEqual(step.kind, "ow_walk_to")
        self.assertEqual(step.args, {"x": 380, "y": 450, "area": 0x23, "tolerance": 4, "nearest": False,
                                     "smooth": True, "max_replans": 16, "max_frames": 7200})

    def test_area_optional_and_large_coords(self):
        step = self.parse({"ow_walk_to": {"x": 1000, "y": 900, "nearest": True, "smooth": False}})
        self.assertIsNone(step.args["area"])
        self.assertTrue(step.args["nearest"])
        self.assertFalse(step.args["smooth"])

    def test_rejects_bad_input(self):
        for bad in ({"x": 10}, {"x": 10, "y": 10, "clearance_px": 2}, {"x": 1024, "y": 0},
                    {"x": 0, "y": 0, "area": "0xC0"}, {"x": 0, "y": 0, "tolerance": 0}, "up"):
            with self.subTest(bad=bad), self.assertRaises(SceneError):
                self.parse({"ow_walk_to": bad})


class BeanProofSharesRouter(unittest.TestCase):
    def test_no_private_router_copy(self):
        source = (REPO / "Tests" / "native" / "magic_bean_network_proof.py").read_text()
        self.assertIn("from scene_director import ow_pathfind", source)
        self.assertNotIn("class OverworldTiles", source)


if __name__ == "__main__":
    unittest.main()
