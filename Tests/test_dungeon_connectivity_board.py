"""Regression checks for misleading route links in dungeon review boards."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1] / "Scripts/Rooms/dungeon_connectivity_board.py"
spec = importlib.util.spec_from_file_location("connectivity_board", SCRIPT)
board = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board)


def door(direction, x, y):
    return {"direction": direction, "tile_x": x, "tile_y": y, "type_id": "0x00"}


class ConnectivityBoardTests(unittest.TestCase):
    def test_stairs_and_disconnected_rooms_cannot_rearrange_address_grid(self):
        positions = board.place_rooms([0x90, 0x91, 0xA0], {},
                                     {0x90: [{"label": "To 160"}]})
        self.assertEqual(positions, {0x90: (0, 0), 0x91: (1, 0), 0xA0: (0, 1)})

    def test_east_west_do_not_wrap_address_rows(self):
        self.assertNotIn("East", board.grid_neighbors(0x9F))
        self.assertNotIn("West", board.grid_neighbors(0xA0))
        self.assertNotIn("North", board.grid_neighbors(0))
        self.assertNotIn("South", board.grid_neighbors(0x14F))

    def test_requires_reciprocal_aligned_outer_records(self):
        rooms = [0x90, 0x91]
        source = door("East", 58, 14)
        for partner in ([], [door("West", 5, 46)], [door("West", 34, 14)],
                        [{"direction": "West"}], [door("East", 58, 14)]):
            with self.subTest(partner=partner):
                self.assertEqual(board.paired_doors(rooms, {0x90: [source], 0x91: partner}), [])
        matched = board.paired_doors(rooms, {0x90: [source], 0x91: [door("West", 5, 14)]})
        self.assertEqual(len(matched), 1)
        self.assertFalse(matched[0]["traversal_proven"])
        self.assertEqual(matched[0]["axis_tile"], 14)

    def test_missing_or_invalid_coordinates_cannot_make_edges(self):
        for value in (None, True, "5", -1, 64):
            self.assertFalse(board.outer_door(door("West", value, 14)))

    def test_adjacent_images_without_doors_have_no_connector(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            png = root / "room.png"
            Image.new("RGBA", (512, 512), (10, 10, 10, 255)).save(png)
            output = root / "board.png"
            board.stitch({0x90: (0, 0), 0x91: (1, 0)},
                         {0x90: png, 0x91: png}, {}, output)
            with Image.open(output) as result:
                self.assertEqual(result.getpixel((524, 282)), board.BG)

    def test_connector_uses_door_axis_not_room_center(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            png = root / "room.png"
            Image.new("RGBA", (512, 512), (10, 10, 10, 255)).save(png)
            output = root / "board.png"
            doors = {0x90: [door("East", 58, 14)], 0x91: [door("West", 5, 14)]}
            board.stitch({0x90: (0, 0), 0x91: (1, 0)},
                         {0x90: png, 0x91: png}, {}, output,
                         board.paired_doors([0x90, 0x91], doors))
            with Image.open(output) as result:
                self.assertEqual(result.getpixel((524, 154)), (90, 160, 220, 255))
                self.assertEqual(result.getpixel((524, 282)), board.BG)


if __name__ == "__main__":
    unittest.main()
