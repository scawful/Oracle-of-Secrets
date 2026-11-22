from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

OVERWORLD_DIR = Path(__file__).resolve().parents[1]
BUILD_DIR = OVERWORLD_DIR.parent / "Build"
TOOLS_DIR = OVERWORLD_DIR.parent / "Tools"
for _d in (OVERWORLD_DIR, BUILD_DIR, TOOLS_DIR):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import check_placement_ground as cpg  # noqa: E402


class _FakeCtx:
    """Minimal GrammarContext double for deterministic unit testing."""

    def __init__(self, tile_quads: dict[int, tuple[int, int, int, int]]) -> None:
        self._tile_quads = tile_quads
        self.capacity = 0xC0

    def map_label(self, map_id: int) -> str:
        return f"TestMap_0x{map_id:02X}"

    def sprite_name(self, sid: int) -> str:
        return {
            0x00: "Raven",
            0x14: "Sprite_BusinessScrub",
            0x52: "Sprite_Goron",
            0x55: "FireBallZora",
            0x77: "Sprite_DekuLeaf",
            0xA0: "Sprite_DekuScrubNPCs",
            0xAE: "Sprite_SeaUrchin",
        }.get(sid, f"Spr_0x{sid:02X}")

    def tile16_quadrant_types(self, map_id: int, tid: int) -> tuple[int, int, int, int]:
        return self._tile_quads.get(tid, (0x00, 0x00, 0x00, 0x00))


def _make_grid(w: int = 32, h: int = 32, fill: int = 0x010) -> list[list[int]]:
    return [[fill for _ in range(w)] for _ in range(h)]


class PlacementGroundValidatorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tile_quads = {
            0x010: (0x00, 0x00, 0x00, 0x00),  # open walkable grass
            0x011: (0x00, 0x00, 0x00, 0x00),  # walkable dirt path
            0x020: (0x01, 0x01, 0x01, 0x01),  # full solid tree/cliff
            0x021: (0x01, 0x01, 0x00, 0x00),  # 2-quadrant cliff edge
            0x030: (0x08, 0x08, 0x08, 0x08),  # deep water
            0x031: (0x09, 0x09, 0x09, 0x09),  # shallow water
            0x040: (0x20, 0x20, 0x20, 0x20),  # pit/void
            0x050: (0x28, 0x28, 0x28, 0x28),  # jump ledge
            0x060: (0x50, 0x50, 0x50, 0x50),  # interactive bush/rock blocker
            0x070: (0x27, 0x27, 0x01, 0x01),  # door threshold
        }
        self.ctx = _FakeCtx(self.tile_quads)

    def test_ground_sprite_on_open_grass_is_ok(self) -> None:
        grid = _make_grid(fill=0x010)
        rec = cpg.evaluate_placement(
            self.ctx, parent_id=0xB0, phase=1, sx=10, sy=10, raw_x=10, raw_y=10, sid=0x52, agrid=grid
        )
        self.assertEqual(rec["status"], "OK")
        self.assertEqual(rec["findings"], [])
        self.assertEqual(rec["walkable_neighbors"], 4)

    def test_ground_sprite_on_solid_tree_or_cliff_errors(self) -> None:
        grid = _make_grid(fill=0x010)
        grid[5][6] = 0x020
        rec = cpg.evaluate_placement(
            self.ctx, parent_id=0x2D, phase=2, sx=6, sy=5, raw_x=6, raw_y=5, sid=0xA0, agrid=grid
        )
        self.assertEqual(rec["status"], "ERROR")
        self.assertEqual([f["rule_id"] for f in rec["findings"]], ["GROUND-SOLID"])

    def test_ground_sprite_clipping_solid_edge_warns(self) -> None:
        grid = _make_grid(fill=0x010)
        grid[5][6] = 0x021
        rec = cpg.evaluate_placement(
            self.ctx, parent_id=0x36, phase=1, sx=6, sy=5, raw_x=6, raw_y=5, sid=0x52, agrid=grid
        )
        self.assertEqual(rec["status"], "WARN")
        self.assertEqual([f["rule_id"] for f in rec["findings"]], ["GROUND-SOLID-EDGE"])

    def test_ground_sprite_on_deep_water_pit_and_ledge_error(self) -> None:
        for tid, expected_rule in (
            (0x030, "GROUND-WATER"),
            (0x040, "GROUND-PIT"),
            (0x050, "GROUND-LEDGE"),
        ):
            grid = _make_grid(fill=0x010)
            grid[8][8] = tid
            rec = cpg.evaluate_placement(
                self.ctx, parent_id=0xB0, phase=1, sx=8, sy=8, raw_x=8, raw_y=8, sid=0x52, agrid=grid
            )
            self.assertEqual(rec["status"], "ERROR", msg=f"tid=0x{tid:03X}")
            self.assertIn(expected_rule, [f["rule_id"] for f in rec["findings"]])

    def test_ground_sprite_trapped_in_1x1_pocket_warns(self) -> None:
        grid = _make_grid(fill=0x020)
        grid[10][10] = 0x010
        rec = cpg.evaluate_placement(
            self.ctx, parent_id=0xA8, phase=1, sx=10, sy=10, raw_x=10, raw_y=10, sid=0xA0, agrid=grid
        )
        self.assertEqual(rec["status"], "WARN")
        self.assertEqual([f["rule_id"] for f in rec["findings"]], ["GROUND-TRAPPED"])

    def test_ground_sprite_on_interactive_blocker_warns(self) -> None:
        grid = _make_grid(fill=0x010)
        grid[4][4] = 0x060
        rec = cpg.evaluate_placement(
            self.ctx, parent_id=0xA8, phase=1, sx=4, sy=4, raw_x=4, raw_y=4, sid=0x14, agrid=grid
        )
        self.assertEqual(rec["status"], "WARN")
        self.assertEqual([f["rule_id"] for f in rec["findings"]], ["GROUND-BLOCKER"])

    def test_forbid_and_require_tile16_reject_path_tiles(self) -> None:
        grid = _make_grid(fill=0x010)
        grid[12][12] = 0x011  # path tile
        rec = cpg.evaluate_placement(
            self.ctx,
            parent_id=0xA8,
            phase=1,
            sx=12,
            sy=12,
            raw_x=12,
            raw_y=12,
            sid=0xA0,
            agrid=grid,
            forbid_tile16={0x011},
        )
        self.assertEqual(rec["status"], "ERROR")
        self.assertEqual([f["rule_id"] for f in rec["findings"]], ["GROUND-TILE-POLICY"])

        rec_req = cpg.evaluate_placement(
            self.ctx,
            parent_id=0xA8,
            phase=1,
            sx=12,
            sy=12,
            raw_x=12,
            raw_y=12,
            sid=0xA0,
            agrid=grid,
            require_tile16={0x010},
        )
        self.assertEqual(rec_req["status"], "ERROR")
        self.assertEqual([f["rule_id"] for f in rec_req["findings"]], ["GROUND-TILE-POLICY"])

    def test_water_only_amphibious_and_aerial_habitats(self) -> None:
        grid = _make_grid(fill=0x010)
        grid[3][3] = 0x030  # deep water
        grid[4][4] = 0x020  # solid tree

        # Water-only Zora on deep water -> OK; on dry grass -> ERROR
        zora_ok = cpg.evaluate_placement(
            self.ctx, parent_id=0x90, phase=1, sx=3, sy=3, raw_x=3, raw_y=3, sid=0x55, agrid=grid
        )
        self.assertEqual(zora_ok["status"], "OK")
        zora_dry = cpg.evaluate_placement(
            self.ctx, parent_id=0x90, phase=1, sx=2, sy=2, raw_x=2, raw_y=2, sid=0x55, agrid=grid
        )
        self.assertEqual(zora_dry["status"], "ERROR")
        self.assertEqual([f["rule_id"] for f in zora_dry["findings"]], ["GROUND-WATER-REQUIRED"])

        # Amphibious Deku Flower ($77) on grass -> OK, on deep water -> OK, on solid -> ERROR
        leaf_grass = cpg.evaluate_placement(
            self.ctx, parent_id=0xA8, phase=1, sx=2, sy=2, raw_x=2, raw_y=2, sid=0x77, agrid=grid
        )
        leaf_water = cpg.evaluate_placement(
            self.ctx, parent_id=0x2D, phase=1, sx=3, sy=3, raw_x=3, raw_y=3, sid=0x77, agrid=grid
        )
        leaf_solid = cpg.evaluate_placement(
            self.ctx, parent_id=0xA8, phase=1, sx=4, sy=4, raw_x=4, raw_y=4, sid=0x77, agrid=grid
        )
        self.assertEqual(leaf_grass["status"], "OK")
        self.assertEqual(leaf_water["status"], "OK")
        self.assertEqual(leaf_solid["status"], "ERROR")

        # Aerial Raven ($00) on solid tree -> OK; OOB -> ERROR
        raven_tree = cpg.evaluate_placement(
            self.ctx, parent_id=0x10, phase=1, sx=4, sy=4, raw_x=4, raw_y=4, sid=0x00, agrid=grid
        )
        self.assertEqual(raven_tree["status"], "OK")
        raven_oob = cpg.evaluate_placement(
            self.ctx, parent_id=0x10, phase=1, sx=40, sy=40, raw_x=40, raw_y=40, sid=0x00, agrid=grid
        )
        self.assertEqual(raven_oob["status"], "ERROR")
        self.assertEqual([f["rule_id"] for f in raven_oob["findings"]], ["GROUND-OOB"])

    def test_large_area_maps_physical_quadrant_id(self) -> None:
        grid = _make_grid(w=64, h=64, fill=0x010)
        grid[35][40] = 0x020
        rec = cpg.evaluate_placement(
            self.ctx, parent_id=0xB0, phase=1, sx=40, sy=35, raw_x=40, raw_y=35, sid=0x52, agrid=grid
        )
        self.assertEqual(rec["parent_id"], "0xB0")
        self.assertEqual(rec["map_id"], "0xB9")  # +8 (south) +1 (east)
        self.assertEqual(rec["local_x"], 8)
        self.assertEqual(rec["local_y"], 3)
        self.assertEqual(rec["status"], "ERROR")

    def test_parse_helpers_and_proposals_loader(self) -> None:
        self.assertEqual(cpg.parse_phases("1,2"), [1, 2])
        self.assertEqual(cpg.parse_hex_set("0x034,$035,10"), {0x034, 0x035, 10})
        with self.assertRaises(ValueError):
            cpg.parse_phases("3")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "props.json"
            p.write_text(json.dumps({"placements": [{"map": "0xB0", "x": 14, "y": 20, "sprite": "$52", "phase": 2}]}))
            rows = cpg._load_proposals(p)
            self.assertEqual(rows, [{"map_id": 0xB0, "phase": 2, "x": 14, "y": 20, "sid": 0x52}])

    def test_empty_contact_sheet_writes_valid_png(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "empty.png"
            cpg.render_contact_sheet(Path(tmp) / "unused.sfc", self.ctx, [], out, use_z3ed=False)
            self.assertTrue(out.is_file())
            with Image.open(out) as im:
                self.assertGreater(im.width, 100)
                self.assertGreater(im.height, 40)


if __name__ == "__main__":
    unittest.main()
