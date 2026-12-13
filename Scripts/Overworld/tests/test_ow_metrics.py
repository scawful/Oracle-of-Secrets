#!/usr/bin/env python3
"""Unit tests for Scripts/Overworld/ow_metrics.py (L332, synthetic fixtures only).

Zero ROM files and zero optional third-party packages (e.g. Pillow) are required.
"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
from typing import Any
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ow_metrics  # noqa: E402


# ---------------------------------------------------------------------------
# Synthetic test fixture builders (no ROMs)
# ---------------------------------------------------------------------------
def make_grid(fill: bool = False, width: int = 32, height: int = 32) -> list[list[bool]]:
    return [[fill for _ in range(width)] for _ in range(height)]


def paint_rect(
    grid: list[list[bool]],
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    val: bool = True,
) -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            grid[y][x] = val


def put_u16(buf: bytearray, off: int, val: int) -> None:
    buf[off] = val & 0xFF
    buf[off + 1] = (val >> 8) & 0xFF


def put_u24(buf: bytearray, off: int, val: int) -> None:
    buf[off] = val & 0xFF
    buf[off + 1] = (val >> 8) & 0xFF
    buf[off + 2] = (val >> 16) & 0xFF


def make_screen_record(
    map_id: int,
    *,
    world: str = "Kalyxo",
    label: str | None = None,
    min_lane: int | None = 4,
    dead_ends: int = 1,
    walkable_fraction: float = 0.50,
    sprite_count: int = 5,
    hazard_count: int = 3,
    secret_density: float = 0.25,
) -> dict[str, Any]:
    return {
        "map_id": f"0x{map_id:02X}",
        "map_id_int": map_id,
        "parent_id": f"0x{map_id:02X}",
        "area_size": "Small",
        "world": world,
        "label": label or f"{world} ${map_id:02X}",
        "metrics": {
            "min_main_route_lane_width": min_lane,
            "dead_end_count": dead_ends,
            "walkable_fraction": walkable_fraction,
            "sprite_count": sprite_count,
            "hazard_count": hazard_count,
            "secret_density": secret_density,
        },
        "breakdown": {
            "route_kind": "border_to_border" if min_lane is not None else "none",
            "portal_count": 2 if min_lane is not None else 0,
            "border_portal_sides": ["E", "W"] if min_lane is not None else [],
            "interior_portal_count": 0,
            "cul_de_sac_count": dead_ends,
            "sealed_pocket_count": 0,
            "rewarded_dead_end_count": 0,
            "unrewarded_dead_end_count": dead_ends,
            "walkable_subtiles": int(round(walkable_fraction * 4096)),
            "walkable_tile16_count": int(round(walkable_fraction * 1024)),
            "interactive_tile16_count": 0,
            "shallow_water_fraction": 0.0,
            "deep_water_fraction": 0.0,
            "interactive_fraction": 0.0,
            "solid_fraction": round(1.0 - walkable_fraction, 4),
            "traversable_fraction": walkable_fraction,
            "terrain_hazard_tiles": 0,
            "enemy_count": hazard_count,
            "env_hazard_sprite_count": 0,
            "harmless_sprite_count": max(0, sprite_count - hazard_count),
            "secret_count": 1 if secret_density > 0 else 0,
            "hidden_item_count": 1 if secret_density > 0 else 0,
            "hole_count": 0,
        },
    }


# ---------------------------------------------------------------------------
# 1. Percentiles & Vanilla 5-95 band comparison
# ---------------------------------------------------------------------------
class TestPercentilesAndBands(unittest.TestCase):
    def test_percentile_empty_and_single(self) -> None:
        self.assertIsNone(ow_metrics.percentile([], 0.05))
        self.assertIsNone(ow_metrics.percentile([], 0.95))
        self.assertEqual(ow_metrics.percentile([7.0], 0.05), 7.0)
        self.assertEqual(ow_metrics.percentile([7.0], 0.50), 7.0)
        self.assertEqual(ow_metrics.percentile([7.0], 0.95), 7.0)

    def test_percentile_linear_interpolation_unsorted(self) -> None:
        vals = [60, 0, 100, 20, 80, 40, 10, 90, 30, 70, 50]
        self.assertEqual(ow_metrics.percentile(vals, 0.05), 5.0)
        self.assertEqual(ow_metrics.percentile(vals, 0.25), 25.0)
        self.assertEqual(ow_metrics.percentile(vals, 0.50), 50.0)
        self.assertEqual(ow_metrics.percentile(vals, 0.75), 75.0)
        self.assertEqual(ow_metrics.percentile(vals, 0.95), 95.0)

    def test_compute_bands_skips_none_values(self) -> None:
        screens = [make_screen_record(0x00, world="LW", min_lane=None)]
        for i in range(1, 21):
            screens.append(make_screen_record(i, world="LW", min_lane=i))
        bands = ow_metrics.compute_bands(screens)
        lane_band = bands["min_main_route_lane_width"]
        self.assertEqual(lane_band["count"], 20)
        self.assertEqual(lane_band["skipped_none"], 1)
        self.assertEqual(lane_band["min"], 1.0)
        self.assertEqual(lane_band["max"], 20.0)
        self.assertEqual(lane_band["mean"], 10.5)
        self.assertEqual(lane_band["p05"], 1.95)
        self.assertEqual(lane_band["p95"], 19.05)

    def test_compare_against_vanilla_bands_boundaries_and_sorting(self) -> None:
        vanilla_bands = {
            "min_main_route_lane_width": {"p05": 2.0, "p50": 4.0, "p95": 8.0},
            "dead_end_count": {"p05": 0.0, "p50": 1.0, "p95": 3.0},
            "walkable_fraction": {"p05": 0.20, "p50": 0.50, "p95": 0.80},
            "sprite_count": {"p05": 1.0, "p50": 5.0, "p95": 10.0},
            "hazard_count": {"p05": 0.0, "p50": 3.0, "p95": 7.0},
            "secret_density": {"p05": 0.0, "p50": 0.0, "p95": 1.0},
        }
        oracle_screens = [
            # Exact p05 / p95 boundaries must be IN-BAND (inclusive)
            make_screen_record(
                0x01,
                min_lane=2,
                dead_ends=3,
                walkable_fraction=0.20,
                sprite_count=10,
                hazard_count=0,
                secret_density=1.0,
            ),
            # None metric is never flagged as an outlier
            make_screen_record(
                0x02,
                min_lane=None,
                dead_ends=1,
                walkable_fraction=0.50,
                sprite_count=4,
                hazard_count=2,
                secret_density=0.5,
            ),
            # Two outliers: dead_end_count (excess=1.0) and min_main_route_lane_width (excess=0.1667)
            make_screen_record(
                0x03,
                min_lane=1,
                dead_ends=6,
                walkable_fraction=0.50,
                sprite_count=5,
                hazard_count=3,
                secret_density=0.5,
            ),
        ]

        outliers, summary = ow_metrics.compare_against_vanilla_bands(oracle_screens, vanilla_bands)
        self.assertEqual(summary["oracle_screens_evaluated"], 3)
        self.assertEqual(summary["outlier_screen_count"], 1)
        self.assertEqual(summary["outlier_metric_count"], 2)
        self.assertEqual(len(outliers), 2)

        # Sorted descending by relative_excess
        self.assertEqual(outliers[0]["metric"], "dead_end_count")
        self.assertEqual(outliers[0]["direction"], "HIGH")
        self.assertEqual(outliers[0]["delta_from_band"], 3.0)
        self.assertEqual(outliers[0]["relative_excess"], 1.0)

        self.assertEqual(outliers[1]["metric"], "min_main_route_lane_width")
        self.assertEqual(outliers[1]["direction"], "LOW")
        self.assertEqual(outliers[1]["delta_from_band"], -1.0)
        self.assertEqual(outliers[1]["relative_excess"], 0.1667)

        self.assertEqual(oracle_screens[0]["outliers"], [])
        self.assertEqual(oracle_screens[1]["outliers"], [])
        self.assertEqual(len(oracle_screens[2]["outliers"]), 2)
        self.assertEqual(summary["by_metric"]["dead_end_count"]["high"], 1)
        self.assertEqual(summary["by_metric"]["min_main_route_lane_width"]["low"], 1)


# ---------------------------------------------------------------------------
# 2. Exact square-cover lane width & main-route bottleneck
# ---------------------------------------------------------------------------
class TestSquareCoverAndLaneWidth(unittest.TestCase):
    def test_all_solid_screen(self) -> None:
        walk = make_grid(False)
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertIsNone(topo["min_main_route_lane_width"])
        self.assertEqual(topo["route_kind"], "none")
        self.assertEqual(topo["dead_end_count"], 0)
        self.assertEqual(topo["walkable_tile16_count"], 0)

    def test_open_meadow_full_width_32(self) -> None:
        walk = make_grid(True)
        widths = ow_metrics.compute_square_cover_widths(walk)
        self.assertEqual(widths[0][0], 32)
        self.assertEqual(widths[15][15], 32)
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["min_main_route_lane_width"], 32)
        self.assertEqual(topo["route_kind"], "border_to_border")
        self.assertEqual(topo["dead_end_count"], 0)

    def test_straight_corridors_exact_widths(self) -> None:
        for expected_w in (1, 2, 3, 4):
            walk = make_grid(False)
            paint_rect(walk, 0, 14, 31, 14 + expected_w - 1, True)
            topo = ow_metrics.analyze_screen_topology(walk)
            self.assertEqual(topo["min_main_route_lane_width"], expected_w)
            self.assertEqual(topo["route_kind"], "border_to_border")
            self.assertEqual(topo["dead_end_count"], 0)

    def test_l_bend_width_two_preserves_width_through_corner(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 15, 16, 16, True)
        paint_rect(walk, 15, 15, 16, 31, True)
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["min_main_route_lane_width"], 2)
        self.assertEqual(topo["route_kind"], "border_to_border")
        self.assertEqual(topo["dead_end_count"], 0)

    def test_one_tile_bottleneck_inside_wide_road(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 14, 31, 17, True)
        # Pinch column x=16 down to a 1-tile neck at (16, 15)
        walk[14][16] = False
        walk[16][16] = False
        walk[17][16] = False
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["min_main_route_lane_width"], 1)

    def test_wide_main_road_ignores_narrow_optional_shortcut(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 14, 31, 17, True)
        # Add optional 1-tile parallel shortcut above the main road
        paint_rect(walk, 8, 10, 24, 10, True)
        paint_rect(walk, 8, 11, 8, 13, True)
        paint_rect(walk, 24, 11, 24, 13, True)
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["min_main_route_lane_width"], 4)
        self.assertEqual(topo["dead_end_count"], 0)

    def test_three_portal_mst_detects_narrow_mandatory_branch(self) -> None:
        walk = make_grid(False)
        # 4-tile W-E highway plus 1-tile mandatory branch to N border
        paint_rect(walk, 0, 14, 31, 17, True)
        paint_rect(walk, 15, 0, 15, 13, True)
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["min_main_route_lane_width"], 1)
        self.assertEqual(topo["route_kind"], "border_to_border")

    def test_border_to_interior_dungeon_approach(self) -> None:
        walk = make_grid(False)
        # 3-tile-wide approach road from S border to cave doorway at (15, 11)
        paint_rect(walk, 14, 12, 16, 31, True)
        borders = {
            "N": set(),
            "S": {(14, 31), (15, 31), (16, 31)},
            "W": set(),
            "E": set(),
        }
        topo = ow_metrics.analyze_screen_topology(
            walk,
            open_border_cells=borders,
            interior_anchors=[(15, 11)],  # solid cliff tile; snaps south to (15, 12)
        )
        self.assertEqual(topo["route_kind"], "border_to_interior")
        self.assertEqual(topo["min_main_route_lane_width"], 3)
        self.assertEqual(topo["dead_end_count"], 0)

    def test_interior_to_interior_isolated_valley(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 8, 15, 23, 16, True)
        no_borders = {"N": set(), "S": set(), "W": set(), "E": set()}
        topo = ow_metrics.analyze_screen_topology(
            walk,
            open_border_cells=no_borders,
            interior_anchors=[(8, 15), (23, 15)],
        )
        self.assertEqual(topo["route_kind"], "interior_to_interior")
        self.assertEqual(topo["min_main_route_lane_width"], 2)
        self.assertEqual(topo["dead_end_count"], 0)

    def test_single_portal_has_no_route_width(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 15, 20, 16, 31, True)
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertIsNone(topo["min_main_route_lane_width"])
        self.assertEqual(topo["route_kind"], "none")

    def test_tiny_corner_sliver_ignored_when_primary_route_exists(self) -> None:
        walk = make_grid(False)
        # Primary 4-tile W-E highway (128 cells)
        paint_rect(walk, 0, 14, 31, 17, True)
        # Tiny 3-cell corner sliver touching N and W borders (width 1)
        walk[0][0] = True
        walk[0][1] = True
        walk[1][0] = True
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["min_main_route_lane_width"], 4)


# ---------------------------------------------------------------------------
# 3. Dead-end topology (cul-de-sacs, loops, mouth rocks, Y-tips, pockets)
# ---------------------------------------------------------------------------
class TestDeadEndTopology(unittest.TestCase):
    def test_central_pillar_and_bypass_loop_have_zero_dead_ends(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 12, 31, 19, True)
        paint_rect(walk, 14, 14, 17, 17, False)  # central rock island
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["dead_end_count"], 0)

        # Also test wider detached bypass loop
        walk2 = make_grid(False)
        paint_rect(walk2, 0, 20, 31, 21, True)
        paint_rect(walk2, 8, 13, 24, 14, True)
        paint_rect(walk2, 8, 15, 9, 19, True)
        paint_rect(walk2, 23, 15, 24, 19, True)
        topo2 = ow_metrics.analyze_screen_topology(walk2)
        self.assertEqual(topo2["dead_end_count"], 0)

    def test_single_and_double_blind_alleys(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 15, 31, 16, True)
        # North blind alley (width 2, depth 6 from corridor -> 5 past backbone)
        paint_rect(walk, 15, 9, 16, 14, True)
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["dead_end_count"], 1)
        self.assertEqual(topo["cul_de_sac_count"], 1)
        self.assertEqual(topo["sealed_pocket_count"], 0)

        # Add second south blind alley
        paint_rect(walk, 22, 17, 23, 23, True)
        topo2 = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo2["dead_end_count"], 2)
        self.assertEqual(topo2["cul_de_sac_count"], 2)

    def test_blind_alley_behind_mouth_rock_is_detected(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 15, 31, 16, True)
        paint_rect(walk, 14, 7, 16, 14, True)
        # Rock splitting the mouth into two openings; loop-absorption collapses it
        walk[13][15] = False
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["dead_end_count"], 1)
        self.assertEqual(topo["cul_de_sac_count"], 1)

    def test_blind_alley_branching_off_bypass_loop(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 20, 31, 21, True)
        # Bypass loop above main road
        paint_rect(walk, 8, 13, 24, 14, True)
        paint_rect(walk, 8, 15, 9, 19, True)
        paint_rect(walk, 23, 15, 24, 19, True)
        # Blind alley branching north off the top of the loop
        paint_rect(walk, 15, 6, 16, 12, True)
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["dead_end_count"], 1)
        self.assertEqual(topo["cul_de_sac_count"], 1)

    def test_y_shaped_alley_counts_two_tips_while_wide_chamber_counts_one(self) -> None:
        # Y/T-shaped blind alley with two >= 5-tile arms -> 2 prominent tips
        walk_y = make_grid(False)
        paint_rect(walk_y, 0, 20, 31, 21, True)
        paint_rect(walk_y, 15, 15, 16, 19, True)
        paint_rect(walk_y, 10, 15, 14, 16, True)
        paint_rect(walk_y, 17, 15, 21, 16, True)
        topo_y = ow_metrics.analyze_screen_topology(walk_y)
        self.assertEqual(topo_y["dead_end_count"], 2)
        self.assertEqual(topo_y["cul_de_sac_count"], 2)

        # Wide 6x6 terminal chamber at end of 2-tile neck -> 1 tip (no corner double-count)
        walk_c = make_grid(False)
        paint_rect(walk_c, 0, 20, 31, 21, True)
        paint_rect(walk_c, 15, 16, 16, 19, True)
        paint_rect(walk_c, 13, 10, 18, 15, True)
        topo_c = ow_metrics.analyze_screen_topology(walk_c)
        self.assertEqual(topo_c["dead_end_count"], 1)
        self.assertEqual(topo_c["cul_de_sac_count"], 1)

    def test_shallow_wall_notch_not_counted(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 15, 31, 16, True)
        paint_rect(walk, 15, 13, 16, 14, True)
        topo = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo["dead_end_count"], 0)

    def test_sealed_pocket_vs_water_island_exemption(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 15, 31, 16, True)
        paint_rect(walk, 5, 5, 7, 7, True)  # 3x3 disconnected clearing

        solid_cls = [["walkable" if walk[y][x] else "solid" for x in range(32)] for y in range(32)]
        topo_sealed = ow_metrics.analyze_screen_topology(walk, terrain_classes=solid_cls)
        self.assertEqual(topo_sealed["sealed_pocket_count"], 1)
        self.assertEqual(topo_sealed["dead_end_count"], 1)

        # Surround island with deep water -> reachable by swimming, not a trapped pocket
        water_cls = [row[:] for row in solid_cls]
        for x in range(4, 9):
            water_cls[4][x] = "deep_water"
        topo_island = ow_metrics.analyze_screen_topology(walk, terrain_classes=water_cls)
        self.assertEqual(topo_island["sealed_pocket_count"], 0)
        self.assertEqual(topo_island["dead_end_count"], 0)

        # Surround with ledge -> reachable by jumping down, not a trapped pocket
        ledge_cls = [row[:] for row in solid_cls]
        ledge_cls[4][6] = "ledge"
        topo_ledge = ow_metrics.analyze_screen_topology(walk, terrain_classes=ledge_cls)
        self.assertEqual(topo_ledge["sealed_pocket_count"], 0)
        self.assertEqual(topo_ledge["dead_end_count"], 0)

    def test_rewarded_vs_unrewarded_dead_end_tagging(self) -> None:
        walk = make_grid(False)
        paint_rect(walk, 0, 15, 31, 16, True)
        paint_rect(walk, 15, 9, 16, 14, True)

        topo_unrew = ow_metrics.analyze_screen_topology(walk)
        self.assertEqual(topo_unrew["rewarded_dead_end_count"], 0)
        self.assertEqual(topo_unrew["unrewarded_dead_end_count"], 1)

        topo_rew = ow_metrics.analyze_screen_topology(walk, secret_positions={(15, 9)})
        self.assertEqual(topo_rew["rewarded_dead_end_count"], 1)
        self.assertEqual(topo_rew["unrewarded_dead_end_count"], 0)


# ---------------------------------------------------------------------------
# 4. Sub-screen bucketing & binary ROM parsers (synthetic byte buffers)
# ---------------------------------------------------------------------------
class TestSubscreenAndRomParsers(unittest.TestCase):
    def test_resolve_subscreen_all_area_sizes(self) -> None:
        # Small (0): 32x32
        self.assertEqual(ow_metrics.resolve_subscreen(0x10, 0, 15, 20), (0x10, 15, 20))
        self.assertIsNone(ow_metrics.resolve_subscreen(0x10, 0, 32, 0))
        self.assertIsNone(ow_metrics.resolve_subscreen(0x10, 0, 0, 32))
        # Large (1): 64x64 -> NW(+0), NE(+1), SW(+8), SE(+9)
        self.assertEqual(ow_metrics.resolve_subscreen(0x00, 1, 5, 6), (0x00, 5, 6))
        self.assertEqual(ow_metrics.resolve_subscreen(0x00, 1, 35, 6), (0x01, 3, 6))
        self.assertEqual(ow_metrics.resolve_subscreen(0x00, 1, 5, 40), (0x08, 5, 8))
        self.assertEqual(ow_metrics.resolve_subscreen(0x00, 1, 63, 63), (0x09, 31, 31))
        self.assertIsNone(ow_metrics.resolve_subscreen(0x00, 1, 64, 0))
        # Wide (2): 64x32 -> W(+0), E(+1)
        self.assertEqual(ow_metrics.resolve_subscreen(0x20, 2, 40, 10), (0x21, 8, 10))
        self.assertIsNone(ow_metrics.resolve_subscreen(0x20, 2, 10, 32))
        # Tall (3): 32x64 -> N(+0), S(+8)
        self.assertEqual(ow_metrics.resolve_subscreen(0x20, 3, 10, 40), (0x28, 10, 8))
        self.assertIsNone(ow_metrics.resolve_subscreen(0x20, 3, 32, 10))

    def test_parse_sprites_vanilla_large_bucketing_and_child_skip(self) -> None:
        rom = bytearray(0x50000)

        def parent_sz(m: int) -> tuple[int, int]:
            if m in (0x00, 0x01, 0x08, 0x09):
                return (0x00, 1)
            return (m, 0)

        # Phase 1 table at 0x04C901: map $00 points to $09:C000 (PC 0x04C000)
        put_u16(rom, 0x04C901 + 0x00 * 2, 0xC000)
        rom[0x04C000:0x04C007] = bytes([
            5, 10, 0x08,    # NW ($00) at (10, 5)
            35, 40, 0x41,   # SE ($09) at (8, 3)
            0xFF,
        ])
        # Child map $01 points to decoy data that MUST be skipped
        put_u16(rom, 0x04C901 + 0x01 * 2, 0xC020)
        rom[0x04C020:0x04C024] = bytes([1, 2, 0x99, 0xFF])

        res = ow_metrics.parse_sprites_for_rom(
            bytes(rom),
            phase=1,
            capacity=128,
            zs_ver=0,
            native_tables={},
            parent_and_size_fn=parent_sz,
        )
        self.assertEqual(res, {0x00: [(10, 5, 0x08)], 0x09: [(8, 3, 0x41)]})

    def test_parse_sprites_rev5_native_standard_and_tail_maps(self) -> None:
        rom = bytearray(0x270000)
        native_tables = {
            "sprite_phase1": 0x230000,  # Bank $46 PC 0x230000
            "_tail_actor_bank": 0x4C,   # Bank $4C PC 0x260000..0x267FFF
        }
        # Standard map $10 uses native pointer slot + Bank $09 ($09:C000 -> PC 0x04C000)
        put_u16(rom, 0x230000 + 0x10 * 2, 0xC000)
        rom[0x04C000:0x04C004] = bytes([12, 14, 0x12, 0xFF])

        # Tail map $A5 uses native pointer slot + Bank $4C ($4C:9000 -> PC 0x261000)
        put_u16(rom, 0x230000 + 0xA5 * 2, 0x9000)
        rom[0x261000:0x261004] = bytes([7, 9, 0x88, 0xFF])

        res = ow_metrics.parse_sprites_for_rom(
            bytes(rom),
            phase=1,
            capacity=192,
            zs_ver=3,
            native_tables=native_tables,
            parent_and_size_fn=lambda m: (m, 0),
        )
        self.assertEqual(res, {0x10: [(14, 12, 0x12)], 0xA5: [(9, 7, 0x88)]})

    def test_parse_hidden_items_vanilla_and_rev5_shared_bank(self) -> None:
        rom = bytearray(0x0E0000)
        rom[ow_metrics.PC_OW_ITEMS_BANK] = 0x1B  # Bank $1B -> PC 0x0D8000..0x0DFFFF
        put_u24(rom, ow_metrics.PC_OW_ITEMS_PTR_LONG, 0x1BC2F9)  # PC 0x0DC2F9

        def parent_sz(m: int) -> tuple[int, int]:
            if m in (0x00, 0x01, 0x08, 0x09):
                return (0x00, 1)
            return (m, 0)

        # Map $00 -> $1B:D000 (PC 0x0DD000): 1 real item at (36, 34) + two Nothing entries
        put_u16(rom, 0x0DC2F9 + 0x00 * 2, 0xD000)
        pos_val = ((34 << 6) + 36) << 1  # 0x1148
        rom[0x0DD000:0x0DD00B] = bytes([
            pos_val & 0xFF, (pos_val >> 8) & 0xFF, 0x05,  # Heart Piece in SE ($09) at (4, 2)
            0x02, 0x00, 0x00,                              # Nothing ($00) -> skipped
            0x04, 0x00, 0x16,                              # Nothing ($16) -> skipped
            0xFF, 0xFF,
        ])
        # Child page $01 decoy must be skipped
        put_u16(rom, 0x0DC2F9 + 0x01 * 2, 0xD020)
        rom[0x0DD020:0x0DD025] = bytes([0x04, 0x00, 0x05, 0xFF, 0xFF])

        res_vanilla = ow_metrics.parse_hidden_items_for_rom(
            bytes(rom),
            capacity=128,
            zs_ver=0,
            native_tables={},
            parent_and_size_fn=parent_sz,
        )
        self.assertEqual(res_vanilla, {0x09: [(4, 2, 0x05)]})

        # Rev5 native Record 23 table at PC 0x0DC500 still uses shared bank 0x1B from 0x0DC8BF
        put_u16(rom, 0x0DC500 + 0xA5 * 2, 0xD100)  # PC 0x0DD100
        pos_a5 = ((6 << 6) + 5) << 1  # 0x030A
        rom[0x0DD100:0x0DD105] = bytes([
            pos_a5 & 0xFF, (pos_a5 >> 8) & 0xFF, 0x09,
            0xFF, 0xFF,
        ])
        res_native = ow_metrics.parse_hidden_items_for_rom(
            bytes(rom),
            capacity=192,
            zs_ver=3,
            native_tables={"hidden_items": 0x0DC500, "_tail_actor_bank": 0x4C},
            parent_and_size_fn=lambda m: (m, 0),
        )
        self.assertEqual(res_native, {0xA5: [(5, 6, 0x09)]})

    def test_parse_holes_legacy_expanded_and_dedup(self) -> None:
        rom = bytearray(0x0DC000)
        # Sentinel-fill legacy hole table and entrance table
        for i in range(ow_metrics.OW_HOLE_COUNT):
            put_u16(rom, ow_metrics.PC_OW_HOLE_POS + i * 2, 0xFFFF)
            put_u16(rom, ow_metrics.PC_OW_HOLE_AREA + i * 2, 0xFFFF)
        for i in range(ow_metrics.OW_ENT_COUNT):
            put_u16(rom, ow_metrics.PC_OW_ENT_AREA + i * 2, 0xFFFF)
            put_u16(rom, ow_metrics.PC_OW_ENT_POS + i * 2, 0xFFFF)

        # Legacy hole #0 on map $12 at (10, 14)
        idx0 = (14 << 6) + 10
        pos0 = ((idx0 << 1) - 0x400) & 0xFFFF
        put_u16(rom, ow_metrics.PC_OW_HOLE_POS, pos0)
        put_u16(rom, ow_metrics.PC_OW_HOLE_AREA, 0x12)
        rom[ow_metrics.PC_OW_HOLE_ENTRANCE] = 0x04

        # Enable expanded entrance marker (!= 0xB8) and add 1 duplicate + 1 new expanded hole
        rom[ow_metrics.PC_OW_EXPANDED_ENT_MARKER] = 0x00
        put_u16(rom, ow_metrics.PC_OW_ENT_AREA, 0x12)
        put_u16(rom, ow_metrics.PC_OW_ENT_POS, 0x8000 | (idx0 << 1))
        rom[ow_metrics.PC_OW_ENT_ID] = 0x04

        idx1 = (8 << 6) + 20
        put_u16(rom, ow_metrics.PC_OW_ENT_AREA + 2, 0x12)
        put_u16(rom, ow_metrics.PC_OW_ENT_POS + 2, 0x8000 | (idx1 << 1))
        rom[ow_metrics.PC_OW_ENT_ID + 1] = 0x07

        holes_vanilla = ow_metrics.parse_holes_for_rom(
            bytes(rom),
            capacity=128,
            is_vanilla=True,
            parent_and_size_fn=lambda m: (m, 0),
        )
        self.assertEqual(holes_vanilla, {0x12: [(10, 14, 0x04)]})

        holes_oracle = ow_metrics.parse_holes_for_rom(
            bytes(rom),
            capacity=192,
            is_vanilla=False,
            parent_and_size_fn=lambda m: (m, 0),
        )
        self.assertEqual(holes_oracle, {0x12: [(10, 14, 0x04), (20, 8, 0x07)]})


# ---------------------------------------------------------------------------
# 5. Sprite / hazard classification & secret density
# ---------------------------------------------------------------------------
class TestSpriteHazardAndSecretDensity(unittest.TestCase):
    def test_classify_overworld_sprite_oracle_vs_vanilla(self) -> None:
        props = [(True, 0, 2)] * 256
        props[0x08] = (False, 4, 1)    # Octorok (enemy)
        props[0x66] = (False, 255, 3)  # Vanilla Wall Cannon / Oracle Stretch-Mushroom
        props[0x25] = (False, 0, 1)    # TalkingTree / VillageDog
        props[0x07] = (False, 2, 1)    # BeanVendor NPC in Oracle
        props[0x99] = (True, 0, 2)     # Custom boss overridden by registry

        synth_registry = {
            "sprites": {
                "0x66": {
                    "oracle_name": "StretchMushroom",
                    "category": "object",
                    "harmless": True,
                    "hazard_exempt": True,
                    "damage_class": 2,
                },
                "0x99": {
                    "oracle_name": "SyntheticBoss",
                    "category": "boss",
                    "harmless": False,
                    "hazard_exempt": False,
                    "damage_class": 3,
                },
            }
        }

        # Standard enemy in both modes
        self.assertEqual(
            ow_metrics.classify_overworld_sprite(0x08, is_vanilla=True, sprite_props=props),
            "enemy",
        )
        self.assertEqual(
            ow_metrics.classify_overworld_sprite(
                0x08, is_vanilla=False, sprite_props=props, oracle_registry=synth_registry
            ),
            "enemy",
        )

        # $66: env_hazard in vanilla, harmless in Oracle
        self.assertEqual(
            ow_metrics.classify_overworld_sprite(0x66, is_vanilla=True, sprite_props=props),
            "env_hazard",
        )
        self.assertEqual(
            ow_metrics.classify_overworld_sprite(
                0x66, is_vanilla=False, sprite_props=props, oracle_registry=synth_registry
            ),
            "harmless",
        )

        # $59 Boulder: env_hazard
        self.assertEqual(
            ow_metrics.classify_overworld_sprite(0x59, is_vanilla=True, sprite_props=props),
            "env_hazard",
        )

        # $25 and $07 NPCs: harmless
        self.assertEqual(
            ow_metrics.classify_overworld_sprite(0x25, is_vanilla=True, sprite_props=props),
            "harmless",
        )
        self.assertEqual(
            ow_metrics.classify_overworld_sprite(0x07, is_vanilla=False, sprite_props=props),
            "harmless",
        )

        # $99 custom boss via registry: enemy
        self.assertEqual(
            ow_metrics.classify_overworld_sprite(
                0x99, is_vanilla=False, sprite_props=props, oracle_registry=synth_registry
            ),
            "enemy",
        )

    def test_compute_secret_density(self) -> None:
        self.assertEqual(ow_metrics.compute_secret_density(0, 500), 0.0)
        self.assertEqual(ow_metrics.compute_secret_density(0, 0), 0.0)
        self.assertEqual(ow_metrics.compute_secret_density(2, 400), 0.5)
        # Low-walkable rocky screens floor denominator at max(walkable + interactive, 16)
        self.assertEqual(ow_metrics.compute_secret_density(1, 5, interactive_tile16_count=3), 6.25)
        self.assertEqual(ow_metrics.compute_secret_density(1, 5, interactive_tile16_count=20), 4.0)


# ---------------------------------------------------------------------------
# 6. Map filter parsing
# ---------------------------------------------------------------------------
class TestMapSpecParsing(unittest.TestCase):
    def test_parse_map_spec_presets_ranges_and_errors(self) -> None:
        default_oracle = [m for m in range(192) if m not in ow_metrics.NON_PLAYABLE_SW_PAGES]

        all_maps = ow_metrics.parse_map_spec("all", capacity=192, default_maps=default_oracle)
        self.assertNotIn(0x88, all_maps)
        self.assertIn(0xA0, all_maps)

        sw_maps = ow_metrics.parse_map_spec("special", capacity=192, default_maps=default_oracle)
        self.assertTrue(all(m >= 0x80 for m in sw_maps))
        self.assertNotIn(0x88, sw_maps)

        # Explicit hex ID still works even for excluded overlay pages
        self.assertEqual(
            ow_metrics.parse_map_spec("0x88", capacity=192, default_maps=default_oracle),
            [0x88],
        )
        self.assertEqual(
            ow_metrics.parse_map_spec("$00..$03,0x40", capacity=192, default_maps=default_oracle),
            [0x00, 0x01, 0x02, 0x03, 0x40],
        )
        self.assertEqual(
            ow_metrics.parse_map_spec("kalyxo", capacity=192, default_maps=default_oracle),
            list(range(0x00, 0x40)),
        )

        with self.assertRaises(ValueError):
            ow_metrics.parse_map_spec("0x05-0x02", capacity=192, default_maps=default_oracle)
        with self.assertRaises(ValueError):
            ow_metrics.parse_map_spec("0xFF", capacity=192, default_maps=default_oracle)


# ---------------------------------------------------------------------------
# 7. Report JSON, Markdown outlier table & Advisory CLI (exit 0 with outliers)
# ---------------------------------------------------------------------------
class TestReportMarkdownAndAdvisoryCli(unittest.TestCase):
    def _synthetic_vanilla_baseline(self) -> dict[str, Any]:
        vanilla_screens: list[dict[str, Any]] = []
        for i in range(20):
            world = "LW" if i < 10 else "DW"
            map_id = i if i < 10 else (0x40 + i - 10)
            vanilla_screens.append(
                make_screen_record(
                    map_id,
                    world=world,
                    min_lane=3 + (i % 4),        # range 3..6
                    dead_ends=i % 3,             # range 0..2
                    walkable_fraction=0.35 + (i % 5) * 0.08,  # 0.35..0.67
                    sprite_count=3 + (i % 5),    # 3..7
                    hazard_count=2 + (i % 4),    # 2..5
                    secret_density=0.0 if i % 2 == 0 else 0.5,
                )
            )
        return ow_metrics.build_vanilla_baseline_payload(
            vanilla_screens,
            vanilla_rom_path="/synthetic/zelda3.sfc",
            vanilla_sha256="a" * 64,
            canonical_us_1_0=True,
            phase=1,
        )

    def test_build_comparison_report_and_markdown_table(self) -> None:
        baseline = self._synthetic_vanilla_baseline()
        self.assertEqual(baseline["kind"], "vanilla_overworld_baseline")
        self.assertTrue(baseline["advisory"])
        self.assertIn("LW", baseline["world_bands"])
        self.assertIn("DW", baseline["world_bands"])

        oracle_screens = [
            make_screen_record(0x00, world="Kalyxo", label="Village", min_lane=4, dead_ends=1),
            make_screen_record(
                0x1A,
                world="Kalyxo",
                label="Tight Canyon",
                min_lane=1,
                dead_ends=7,
                hazard_count=12,
            ),
        ]
        report = ow_metrics.build_comparison_report(
            oracle_screens,
            baseline,
            oracle_rom_path="/synthetic/oos168x.sfc",
            oracle_sha256="b" * 64,
            phase=1,
        )
        self.assertEqual(report["kind"], "overworld_metrics_comparison")
        self.assertTrue(report["advisory"])
        self.assertEqual(report["summary"]["outlier_screen_count"], 1)
        self.assertGreaterEqual(report["summary"]["outlier_metric_count"], 3)

        md = ow_metrics.render_markdown_report(report)
        self.assertIn("# Overworld Design Metrics vs Vanilla ALTTP (5-95 Percentile Band)", md)
        self.assertIn("## Vanilla 5-95 Percentile Bands vs Oracle Distribution", md)
        self.assertIn("## Oracle Outlier Table (Outside Vanilla p05-p95)", md)
        self.assertIn("`0x1A`", md)
        self.assertIn("Tight Canyon", md)
        self.assertIn("**LOW**", md)
        self.assertIn("**HIGH**", md)

        # In-band report renders clean zero-outlier message
        clean_report = ow_metrics.build_comparison_report(
            [oracle_screens[0]],
            baseline,
            oracle_rom_path="/synthetic/oos168x.sfc",
            oracle_sha256="b" * 64,
            phase=1,
        )
        clean_md = ow_metrics.render_markdown_report(clean_report)
        self.assertIn("No Oracle screens fall outside the vanilla 5-95 percentile band", clean_md)

    def test_cli_advisory_exits_zero_even_with_outliers(self) -> None:
        baseline = self._synthetic_vanilla_baseline()
        stub_screens = {
            0x00: make_screen_record(0x00, world="Kalyxo", label="In-Band Screen", min_lane=4, dead_ends=1),
            0x2B: make_screen_record(0x2B, world="Kalyxo", label="Outlier Screen", min_lane=1, dead_ends=8),
        }

        class _StubOracleContext:
            def __init__(self, *_args: Any, **_kwargs: Any) -> None:
                self.capacity = 192

            def default_maps(self, **_kwargs: Any) -> list[int]:
                return [0x00, 0x2B]

            def measure_screen(self, map_id: int) -> dict[str, Any]:
                return stub_screens[map_id]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            baseline_path = tmp_dir / "vanilla_baseline.json"
            fake_rom = tmp_dir / "fake_oracle.sfc"
            out_json = tmp_dir / "ow_metrics.json"
            out_md = tmp_dir / "ow_metrics.md"

            baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
            fake_rom.write_bytes(b"\x00" * 64)

            buf = io.StringIO()
            with mock.patch.object(ow_metrics, "OverworldMetricsContext", _StubOracleContext):
                with contextlib.redirect_stdout(buf):
                    rc = ow_metrics.main([
                        "--rom", str(fake_rom),
                        "--vanilla-baseline-in", str(baseline_path),
                        "--out-json", str(out_json),
                        "--out-md", str(out_md),
                    ])

            self.assertEqual(rc, 0)
            self.assertTrue(out_json.is_file())
            self.assertTrue(out_md.is_file())
            loaded = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(loaded["advisory"])
            self.assertEqual(loaded["summary"]["outlier_screen_count"], 1)
            self.assertGreaterEqual(loaded["summary"]["outlier_metric_count"], 2)
            md_text = out_md.read_text(encoding="utf-8")
            self.assertIn("Outlier Screen", md_text)
            self.assertIn("`0x2B`", md_text)

    def test_cli_usage_errors_and_nonstandard_vanilla_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            fake_vanilla = tmp_dir / "bad_vanilla.sfc"
            fake_vanilla.write_bytes(b"\x00" * 64)
            out_base = tmp_dir / "baseline.json"

            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                self.assertEqual(ow_metrics.main([]), 2)
                self.assertEqual(
                    ow_metrics.main([
                        "--vanilla-rom", str(fake_vanilla),
                        "--write-vanilla-baseline", str(out_base),
                    ]),
                    2,
                )
            self.assertIn("canonical No-Intro US 1.0", err_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
