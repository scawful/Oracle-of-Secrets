"""Focused contact regressions for Oracle overworld route preflight."""

from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from overworld_route_rules import RouteState, assess_contact


class TestOverworldRouteRules(unittest.TestCase):
    def contact(
        self, tile, *, form="link", lift=0, hammer=False, flippers=False,
        direction="up", quadrants=None,
    ):
        state = RouteState(form, lift, hammer, flippers)
        return assess_contact(tile, quadrants or (tile,) * 4, state, direction)

    def test_plain_ground_and_solid(self):
        self.assertEqual(self.contact(0x00)[0], "clear")
        self.assertEqual(self.contact(0x48, quadrants=(0, 0x48, 0, 0))[0], "clear")
        for tile in (0x01, 0x02, 0x03, 0x26, 0x43):
            with self.subTest(tile=tile):
                self.assertEqual(self.contact(tile)[0], "blocked")
        # The route caller checks the other leading-edge probes separately.
        self.assertEqual(self.contact(0, quadrants=(0, 2, 0, 2))[0], "clear")
        self.assertEqual(self.contact(0, quadrants=(0, 0))[0], "requires_native")
        self.assertEqual(self.contact(0, quadrants=(2, 2, 2, 2))[0], "requires_native")

    def test_minish_platform_and_transform(self):
        self.assertEqual(self.contact(0x65, form="gbc")[0], "blocked")
        self.assertEqual(self.contact(0x65)[0], "blocked")
        self.assertEqual(self.contact(0x64)[0], "requires_native")
        for form in ("minish", "moosh"):
            with self.subTest(form=form):
                self.assertEqual(self.contact(0x65, form=form)[0], "requires_native")
                self.assertEqual(
                    self.contact(0x65, form=form, quadrants=(0, 0x65, 0x48, 0x65))[0],
                    "requires_native",
                )
                for incompatible_type in (0x02, 0x08, 0x20):
                    self.assertEqual(
                        self.contact(
                            0x65, form=form, quadrants=(0x65, 0x65, incompatible_type, 0x65),
                        )[0],
                        "blocked",
                    )

    def test_overworld_lift_tiers(self):
        for tile, minimum in ((0x50, 0), (0x51, 0), (0x52, 1), (0x53, 2), (0x55, 1), (0x56, 2)):
            for owned in range(3):
                with self.subTest(tile=tile, owned=owned):
                    expected = "blocked" if owned < minimum else "requires_native"
                    self.assertEqual(self.contact(tile, lift=owned)[0], expected)
        self.assertEqual(self.contact(0x50, form="minish", lift=2)[0], "blocked")
        self.assertEqual(self.contact(0x54)[0], "requires_native")

    def test_hammer_peg_removal_is_an_action(self):
        self.assertEqual(self.contact(0x67)[0], "blocked")
        self.assertEqual(self.contact(0x67, hammer=True)[0], "requires_native")

    def test_water_capability_does_not_prove_entry(self):
        for tile in (0x08, 0x68, 0x6B):
            with self.subTest(tile=tile):
                self.assertEqual(self.contact(tile)[0], "blocked")
                self.assertEqual(self.contact(tile, flippers=True)[0], "requires_native")
                self.assertEqual(self.contact(tile, form="zora")[0], "requires_native")
        self.assertEqual(self.contact(0x09)[0], "requires_native")
        self.assertEqual(self.contact(0x0A)[0], "requires_native")
        self.assertEqual(self.contact(0x6C, flippers=True)[0], "blocked")
        self.assertEqual(self.contact(0x6C, form="zora")[0], "requires_native")
        self.assertEqual(self.contact(0x6F, form="korl")[0], "requires_native")

    def test_ledge_directions_and_diagonal_uncertainty(self):
        for tile, allowed in ((0x28, {"up"}), (0x29, {"down"}), (0x2A, {"left", "right"}),
                              (0x2B, {"left", "right"})):
            for direction in ("up", "down", "left", "right"):
                with self.subTest(tile=tile, direction=direction):
                    expected = "requires_native" if direction in allowed else "blocked"
                    self.assertEqual(self.contact(tile, direction=direction)[0], expected)
        self.assertEqual(self.contact(0x29, direction="south")[0], "requires_native")
        self.assertEqual(self.contact(0x28, direction="")[0], "requires_native")
        self.assertEqual(self.contact(0x2F, direction="north")[0], "requires_native")

    def test_unknown_and_other_stateful_contacts(self):
        for tile in (0x10, 0x22, 0x4B, 0x57, 0x80, 0xFF):
            with self.subTest(tile=tile):
                self.assertEqual(self.contact(tile)[0], "requires_native")


if __name__ == "__main__":
    unittest.main()
