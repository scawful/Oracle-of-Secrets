import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_map_boundaries as edges


class Parent:
    capacity = 192

    def __init__(self):
        self.grid = [[0] * 32 for _ in range(32)]
        self.edge_perms = [15] * 64
        self.edge_perms[0x26] &= ~edges.EG_U
        self.edge_perms[0x27] &= ~(edges.EG_U | edges.EG_R)
        self.edge_perms[0x2F] &= ~edges.EG_R
        self.grids = {
            p: [row.copy() for row in self.grid] for p in (0xA6, 0xA7, 0xAE, 0xAF)
        }
        for p in (0xA6, 0xA7):
            self.grids[p][0] = [1] * 32
        for p in (0xA7, 0xAF):
            for row in self.grids[p]:
                row[-1] = 1

    def area_grid(self, map_id):
        return 0xA6, 1, [[0] * 64 for _ in range(64)]

    def screen_grid(self, p):
        return self.grids.get(p, self.grid)

    def tile16_quadrant_classes(self, page, tile):
        return ("solid" if tile else "deep_water",) * 4


class DirectionTests(unittest.TestCase):
    def test_one_water_cell_on_forbidden_edge_fails_despite_guard(self):
        ctx = Parent()
        self.assertFalse(edges.audit(ctx, 0xA6, {"north", "east"})["issues"])
        ctx.grids[0xAF][18][-1] = 0
        result = edges.audit(ctx, 0xA6, {"north", "east"})
        self.assertEqual(len(result["issues"]), 1)
        self.assertIn("$AF east", result["issues"][0])

    def test_open_one_way_internal_edge_cannot_mask_the_reverse_refusal(self):
        ctx = Parent()
        ctx.edge_perms[0x27] &= ~edges.EG_L
        self.assertIn(
            "$A7 west", edges.audit(ctx, 0xA6, {"north", "east"})["issues"][0]
        )

    def test_missing_compiled_symbols_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "missing edge-guard"):
            edges.compiled_permissions(b"", "")
