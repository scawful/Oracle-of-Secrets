import sys
import unittest
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import canopy_basin as basin


class FormationTests(unittest.TestCase):
    def test_formation_origins_must_be_integer_coordinates(self):
        ground = {(0, 0), (1, 0), (0, 1)}
        bridge = {"name": "bank", "tiles": [[9, None]]}
        for pos in [(True, 0), (0, False), (0.0, 1), (1, 0.0), ("0", 1), (None, 0)]:
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                basin.feature_cells([dict(bridge, origin=list(pos))], ground)
        for pos in sorted(ground):
            with self.subTest(pos=pos):
                feature = dict(bridge, origin=list(pos))
                painted, layout = basin.feature_cells([feature], ground)
                self.assertEqual(painted, {pos: 9})
                self.assertEqual(layout, [
                    {"name": "bank", "origin": list(pos), "painted_tile16": 1}
                ])

    def test_bridge_reserves_only_painted_cells_and_prevents_tree_overlap(self):
        ground = {(0, 0): 4, (1, 0): 4}
        bridge = {"name": "bank", "origin": [0, 0], "tiles": [[9, None]]}
        painted, _ = basin.feature_cells([bridge], set(ground))
        trees, count = basin.fit_trees(
            ground, {"fill": 4}, [[5]], 2, 1, set(), Random(0), painted
        )
        self.assertEqual(count, 1)
        self.assertEqual(trees[0]["xy"], [1, 0])
        self.assertEqual(ground[(0, 0)], 4)

    def test_protected_ground_and_overlapping_formations_are_rejected(self):
        bridge = {"name": "bank", "origin": [0, 0], "tiles": [[9]]}
        for features, eligible in [([bridge], set()), ([bridge, bridge], {(0, 0)})]:
            with self.assertRaisesRegex(
                ValueError, "protected ground or another formation"
            ):
                basin.feature_cells(features, eligible)

    def test_empty_source_fails_before_placement(self):
        with self.assertRaisesRegex(ValueError, "nonempty"):
            basin.generate([], [], {}, 0)
        with self.assertRaisesRegex(ValueError, "nonempty"):
            basin.fit_trees({}, {}, [], 2, 2, set(), Random(0), set())
