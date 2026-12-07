#!/usr/bin/env python3
"""Unit tests for Lyra biome catalog, ow_sculpt.py autotiler, and ow_review_sheet.py."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Overworld", "Scripts/Build", "Scripts/Tools"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lyra_biome_catalog as lbc  # noqa: E402
import ow_review_sheet as ors  # noqa: E402
import ow_sculpt as ows  # noqa: E402


def _make_clean_island_grid(
    width: int = 32,
    height: int = 32,
    *,
    with_cove: bool = False,
    with_cliff: bool = False,
    with_stairs: bool = False,
    with_path: bool = False,
) -> list[str]:
    """Build a valid 32x32 or 64x64 nested deep->shallow->sand->grass island."""
    g = [["~"] * width for _ in range(height)]
    # Shallow ring: x=3..28, y=3..28 (beveled outer corners for smooth fang-free ALTTP water curves)
    sx0, sx1 = 3, width - 4
    sy0, sy1 = 3, height - 4
    for y in range(sy0, sy1 + 1):
        for x in range(sx0, sx1 + 1):
            g[y][x] = "."
    for cx, cy in ((sx0, sy0), (sx1, sy0), (sx0, sy1), (sx1, sy1)):
        g[cy][cx] = "~"
    # Sand ring: x=6..25, y=6..25
    bx0, bx1 = 6, width - 7
    by0, by1 = 6, height - 7
    for y in range(by0, by1 + 1):
        for x in range(bx0, bx1 + 1):
            g[y][x] = "s"
    # Optional concave south cove in sand (4 tiles wide, 2 deep)
    if with_cove:
        cx0 = width // 2 - 2
        for y in range(by1 - 1, by1 + 1):
            for x in range(cx0, cx0 + 4):
                g[y][x] = "."
    # Grass plateau: x=9..22, y=9..21
    gx0, gx1 = 9, width - 10
    gy0, gy1 = 9, height - 11
    for y in range(gy0, gy1 + 1):
        for x in range(gx0, gx1 + 1):
            g[y][x] = "g"
    # Optional path patch on grass
    if with_path:
        for y in range(gy1 - 4, gy1 - 1):
            for x in range(gx0 + 3, gx0 + 7):
                g[y][x] = "p"
    # Optional raised grass cliff plateau (8x7) inside grass
    if with_cliff:
        px0, px1 = 11, 18
        py0, py1 = 10, 16
        for y in range(py0, py1 + 1):
            for x in range(px0, px1 + 1):
                g[y][x] = "c"
        if with_stairs:
            g[py1][14] = "="
            g[py1][15] = "="
    return ["".join(r) for r in g]


class LyraBiomeCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = lbc.load_catalog()

    def test_catalog_has_both_biomes_and_required_stamps(self) -> None:
        self.assertEqual(self.catalog["schema"], lbc.SCHEMA_NAME)
        self.assertIn("lyra_std", self.catalog["biomes"])
        self.assertIn("lyra_jng", self.catalog["biomes"])
        required_stamps = {
            "oak_tree_4x4",
            "beach_palm_4x5",
            "small_beach_palm_2x2",
            "jungle_palm_4x5",
            "jungle_mini_palm_2x2",
            "round_bush_2x2",
            "cuttable_bush_1x1",
            "wildflowers_1x1",
            "pebble_tuft_1x1",
            "stone_pier_4x4",
            "wood_pier_h_3x3",
            "chest_hut_5x5",
            "stele_4x4",
        }
        self.assertTrue(required_stamps.issubset(set(self.catalog["stamps"].keys())))
        # Zero 0x64 portal hazards anywhere in catalog tile metadata.
        h64 = [k for k, v in self.catalog["tile_metadata"].items() if v.get("hazard_64")]
        self.assertEqual(h64, [])

    def test_lyra_jng_f68_pal2_display_word_overrides_and_edge_table(self) -> None:
        overrides = self.catalog["biomes"]["lyra_jng"]["display_word_overrides"]
        self.assertEqual(overrides["0xF68"], ["0x8870", "0x494C", "0x495B", "0x495C"])
        self.assertEqual(overrides["0xF69"], ["0x494B", "0xC870", "0x495B", "0x495C"])
        self.assertEqual(overrides["0xF6A"], ["0x494B", "0x494C", "0x0870", "0x495C"])
        self.assertEqual(overrides["0xF6B"], ["0x494B", "0x494C", "0x495B", "0x4870"])
        # Verify grass_sand_edges covers 0x034, 0xC82, and all 12 0xF60..0xF6B edge tiles.
        gs = self.catalog["grass_sand_edges"]
        self.assertIn("0x034", gs)
        self.assertIn("0xC82", gs)
        for tid in range(0xF60, 0xF6C):
            self.assertIn(f"0x{tid:03X}", gs)


class OwSculptAutotileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = lbc.load_catalog()
        cls.std = cls.catalog["biomes"]["lyra_std"]
        cls.jng = cls.catalog["biomes"]["lyra_jng"]

    def test_coast_and_grass_corners_std(self) -> None:
        grid = _make_clean_island_grid(with_cove=True)
        tiles, gkind = ows.solve_terrain(grid, self.std)

        # Deep water outside island
        self.assertEqual(tiles[0][0], 0x2C3)
        # Shallow outer corners (beveled fang-free NW/NE/SW/SE) & straight edges
        self.assertEqual(tiles[4][3], 0x2DB)   # NW steep into W coast (below-left of 2D9)
        self.assertEqual(tiles[3][4], 0x2D9)   # N left bevel
        self.assertEqual(tiles[3][10], 0x2D9)  # N straight
        self.assertEqual(tiles[4][28], 0x2DC)  # NE steep into E coast (below-right of 2D9)
        self.assertEqual(tiles[10][3], 0x2F5)  # W straight
        self.assertEqual(tiles[10][28], 0x2DD) # E straight
        self.assertEqual(tiles[27][3], 0x2DA)  # SW outer (above-left of 2F6)
        self.assertEqual(tiles[28][10], 0x2F6) # S straight
        self.assertEqual(tiles[27][28], 0xB04) # SE outer (above-right of 2F6)
        self.assertEqual(tiles[4][4], 0x2BC)   # Shallow fill

        # Sand outer corners & edges + south concave cove
        self.assertEqual(tiles[6][6], 0xB09)   # NW sand
        self.assertEqual(tiles[6][10], 0xC90)  # N sand
        self.assertEqual(tiles[6][25], 0xC91)  # NE sand
        self.assertEqual(tiles[10][6], 0xB14)  # W sand
        self.assertEqual(tiles[10][25], 0xAFF) # E sand
        self.assertEqual(tiles[25][6], 0xB0E)  # SW cap into S beach
        self.assertEqual(tiles[25][25], 0xB08) # SE cap into S beach
        self.assertEqual(tiles[7][7], 0xC82)   # Sand fill
        # Concave south cove corners at y=23 (cove is x=14..17, y=24..25)
        self.assertEqual(tiles[23][13], 0x542) # Inner SE bevel left of cove
        self.assertEqual(tiles[23][14], 0xB02) # Cove S left
        self.assertEqual(tiles[23][15], 0xB10) # Cove S straight
        self.assertEqual(tiles[23][17], 0xB0A) # Cove S right
        self.assertEqual(tiles[23][18], 0xB07) # Inner SW bevel right of cove

        # Grass edges & outer corners
        self.assertEqual(tiles[9][9], 0xF6B)   # NW grass
        self.assertEqual(tiles[9][15], 0xF62)  # N grass
        self.assertEqual(tiles[9][22], 0xF6A)  # NE grass
        self.assertEqual(tiles[15][9], 0xF61)  # W grass
        self.assertEqual(tiles[15][22], 0xF63) # E grass
        self.assertEqual(tiles[21][9], 0xF69)  # SW grass
        self.assertEqual(tiles[21][15], 0xF60) # S grass
        self.assertEqual(tiles[21][22], 0xF68) # SE grass
        self.assertEqual(tiles[15][15], 0x034) # Interior grass
        self.assertEqual(gkind[15][15], "grass")
        self.assertEqual(gkind[9][15], "grass_edge")

    def test_raised_grass_cliff_and_stairs_std(self) -> None:
        grid = _make_clean_island_grid(with_cliff=True, with_stairs=True)
        tiles, gkind = ows.solve_terrain(grid, self.std)

        # Cliff rectangle is x=11..18, y=10..16, stairs at x=14..15
        self.assertEqual(tiles[10][11], 0x1C1) # NW top rim
        self.assertEqual(tiles[10][14], 0x1C2) # N top rim
        self.assertEqual(tiles[10][18], 0x218) # NE top rim
        self.assertEqual(tiles[11][11], 0x234) # NW lip outer
        self.assertEqual(tiles[11][12], 0x231) # NW lip inner
        self.assertEqual(tiles[11][14], 0x225) # N lip
        self.assertEqual(tiles[11][17], 0x273) # NE lip inner
        self.assertEqual(tiles[11][18], 0x0D7) # NE lip outer
        self.assertEqual(tiles[12][11], 0x0CE) # W wall
        self.assertEqual(tiles[12][12], 0x124) # W lip
        self.assertEqual(tiles[12][14], 0x034) # Walkable cliff top!
        self.assertEqual(gkind[12][14], "cliff_top")
        self.assertEqual(tiles[12][17], 0x15B) # E lip
        self.assertEqual(tiles[12][18], 0x0D5) # E wall
        # Stairs cut into south wall (y=13..16, x=13..16)
        self.assertEqual(tiles[13][14], 0x333) # Top post L
        self.assertEqual(tiles[13][15], 0x335) # Top post R
        self.assertEqual(tiles[14][13], 0x277) # Rim L of stairs
        self.assertEqual(tiles[14][14], 0x46D) # Top step L
        self.assertEqual(tiles[14][15], 0x434) # Top step R
        self.assertEqual(tiles[14][16], 0x276) # Rim R of stairs
        self.assertEqual(tiles[15][14], 0x184) # Step L
        self.assertEqual(tiles[15][15], 0x185) # Step R
        self.assertEqual(tiles[16][14], 0x184) # Foot step L
        self.assertEqual(tiles[16][15], 0x185) # Foot step R
        self.assertEqual(gkind[15][14], "cliff_stairs")
        # South cliff corners intact
        self.assertEqual(tiles[14][11], 0x965)
        self.assertEqual(tiles[15][11], 0x0C7)
        self.assertEqual(tiles[16][11], 0x0DB)
        self.assertEqual(tiles[14][18], 0x183)
        self.assertEqual(tiles[15][18], 0x0C8)
        self.assertEqual(tiles[16][18], 0x0CA)

    def test_jungle_terrace_and_path_autotile(self) -> None:
        # 1. Verify dirt_path 8-neighbor corners in lyra_std (0x09E/0x09F/0x0A0 / 0x0A9/0x0C6/0x179 / 0x0AD/0x0A5/0x0A6)
        grid_std_path = _make_clean_island_grid(with_path=True)
        tiles_std, _ = ows.solve_terrain(grid_std_path, self.std, path_style="dirt_path")
        self.assertEqual(tiles_std[17][12], 0x09E) # NW
        self.assertEqual(tiles_std[17][13], 0x09F) # N
        self.assertEqual(tiles_std[17][15], 0x0A0) # NE
        self.assertEqual(tiles_std[18][13], 0x0C6) # Fill
        self.assertEqual(tiles_std[19][12], 0x0AD) # SW
        self.assertEqual(tiles_std[19][15], 0x0A6) # SE

        # 2. Verify jungle_terrace + jungle_boardwalk in lyra_jng
        grid = _make_clean_island_grid(with_cliff=True, with_stairs=False, with_path=True)
        tiles, gkind = ows.solve_terrain(grid, self.jng, path_style="jungle_boardwalk")
        # Jungle terrace uses 13-tile rim around 0xF2C fill
        self.assertEqual(tiles[10][11], 0xF3F) # NW
        self.assertEqual(tiles[10][14], 0xF40) # N
        self.assertEqual(tiles[10][18], 0xF41) # NE
        self.assertEqual(tiles[13][14], 0xF2C) # Terrace interior
        self.assertEqual(gkind[13][14], "cliff_top")
        self.assertEqual(tiles[16][11], 0xF4E) # SW
        self.assertEqual(tiles[16][14], 0xF39) # S
        self.assertEqual(tiles[16][18], 0xF4F) # SE
        # Jungle boardwalk tiles at y=17..19
        self.assertIn(tiles[17][12], (0xF51, 0xF5B))
        self.assertIn(tiles[19][12], (0xF50, 0xF57))

    def test_diagonal_shallow_coast_has_no_sawtooth_inner_triangles(self) -> None:
        # Smooth 45-degree NW diagonal step in shallow water: inner diagonal cell MUST be 0x2BC, not 0x2D8!
        rows = ["~" * 32 for _ in range(32)]
        g = [list(r) for r in rows]
        for y in range(6, 26):
            for x in range(6, 26):
                g[y][x] = "."
        # Carve smooth 2-step NW corner bevel
        g[6][6] = "~"; g[6][7] = "~"; g[7][6] = "~"
        tiles, _ = ows.solve_terrain(["".join(r) for r in g], self.std)
        self.assertEqual(tiles[6][8], 0x2D9)  # Left end of top horizontal rim meets (7,7)=2D8 seamlessly
        self.assertEqual(tiles[7][7], 0x2D8)  # Outer diagonal NW below-left of 2D9
        self.assertEqual(tiles[8][6], 0x2DB)  # Steep NW shoulder entering vertical W coast
        self.assertEqual(tiles[7][8], 0x2BC)  # Inner diagonal MUST be pure shallow fill 0x2BC!
        self.assertEqual(tiles[8][7], 0x2BC)  # Inner diagonal MUST be pure shallow fill 0x2BC!

        # Multi-tile horizontal step on north/south shallow rim MUST use 0x2D9 / 0x2F6 (zero upward/downward spikes!)
        g2 = [list("~" * 32) for _ in range(32)]
        for x in range(10, 22):
            g2[5][x] = "."
        for y in range(6, 20):
            for x in range(7, 25):
                g2[y][x] = "."
        for x in range(10, 22):
            g2[20][x] = "."
        tiles2, _ = ows.solve_terrain(["".join(r) for r in g2], self.std)
        self.assertEqual(tiles2[5][10], 0x2D9)
        self.assertEqual(tiles2[5][21], 0x2D9)
        self.assertEqual(tiles2[20][10], 0x2F6)
        self.assertEqual(tiles2[20][21], 0x2F6)

    def test_64x64_large_area_support(self) -> None:
        grid = _make_clean_island_grid(64, 64)
        bp = {
            "name": "large_test",
            "map": "0xB3",
            "biome": "lyra_std",
            "terrain": grid,
            "stamps": [{"stamp": "oak_tree_4x4", "x": 20, "y": 20}],
        }
        plan = ows.sculpt_blueprint(bp, self.catalog, only_changed=False)
        self.assertEqual(plan["width"], 64)
        self.assertEqual(plan["height"], 64)
        self.assertEqual(plan["stats"]["total_cells"], 4096)
        self.assertEqual(len(plan["changes"]), 4096)

    def test_morphology_rejects_pinch_and_elevation_jump(self) -> None:
        # 1. Elevation jump: grass directly touching deep water
        bad_jump = ["~" * 32 for _ in range(32)]
        bad_jump[10] = "~" * 10 + "gggg" + "~" * 18
        bad_jump[11] = "~" * 10 + "gggg" + "~" * 18
        with self.assertRaises(ows.MorphologyError):
            ows.solve_terrain(bad_jump, self.std)

        # 2. 1-tile pinch in shallow water
        bad_pinch = ["~" * 32 for _ in range(32)]
        bad_pinch[10] = "~" * 10 + "......" + "~" * 16
        with self.assertRaises(ows.MorphologyError):
            ows.solve_terrain(bad_pinch, self.std)

    def test_rejects_1tile_grass_finger_thin_sand_buffer_and_1tile_cove_notch(self) -> None:
        # 1. 1-tile-thin grass finger sticking east into sand ($A5 (15..16,12) regression)
        base = [list(r) for r in _make_clean_island_grid()]
        base[14][23] = "g"
        with self.assertRaises(ows.MorphologyError) as ctx_spike:
            ows.solve_terrain(["".join(r) for r in base], self.std)
        self.assertIn("grass", str(ctx_spike.exception))

        # 2. Grass touching shoreline sand with zero full 0xC82 sand buffer (V F60/B10, V C90/F62 regression)
        thin_sand = [list(r) for r in _make_clean_island_grid()]
        # Push grass north to y=7 (sand N edge is y=6 -> shoreline C90 directly touches grass F62!)
        for x in range(10, 20):
            thin_sand[7][x] = "g"
            thin_sand[8][x] = "g"
        with self.assertRaises(ows.MorphologyError) as ctx_buf:
            ows.solve_terrain(["".join(r) for r in thin_sand], self.std)
        self.assertIn("0xC82", str(ctx_buf.exception))

        # 3. 1-tile-wide south cove notch in sand (would emit broken H 542|B10|B07 instead of B02/B0A)
        notch = [list(r) for r in _make_clean_island_grid()]
        notch[25][15] = "."
        with self.assertRaises(ows.MorphologyError) as ctx_notch:
            ows.solve_terrain(["".join(r) for r in notch], self.std)
        self.assertIn("0xB02/0xB0A", str(ctx_notch.exception))

    def test_auto_smooth_repairs_rough_island_to_zero_audit_findings(self) -> None:
        # Deliberately rough sketch violating ALL 4 rules:
        # - no shallow collar around sand, thin 1-tile sand around grass,
        # - 1-tile grass spike sticking east, and 1-tile south sand cove notch.
        g = [list("~" * 32) for _ in range(32)]
        for y in range(8, 23):
            for x in range(8, 24):
                g[y][x] = "s"
        for y in range(9, 21):
            for x in range(9, 22):
                g[y][x] = "g"
        g[14][22] = "g"  # 1-tile grass spike
        g[22][15] = "."  # 1-tile south cove notch
        rough = ["".join(r) for r in g]

        with self.assertRaises(ows.MorphologyError):
            ows.solve_terrain(rough, self.std)

        bp = {
            "name": "auto_smooth_recovery",
            "map": "0xBD",
            "biome": "lyra_std",
            "auto_smooth": True,
            "terrain": rough,
            "stamps": [{"stamp": "oak_tree_4x4", "x": 13, "y": 13}],
        }
        plan = ows.sculpt_blueprint(bp, self.catalog, only_changed=False)
        resolved = plan["_resolved_grid"]
        self.assertEqual(ows.audit_tile_grid(resolved, self.catalog, map_label="0xBD"), [])

    def test_audit_tile_grid_catches_all_six_phase4_bug_classes(self) -> None:
        # Clean sculpted grid produces 0 audit findings.
        grid = _make_clean_island_grid(with_cove=True, with_cliff=True, with_stairs=True)
        clean_tiles, _ = ows.solve_terrain(grid, self.std)
        self.assertEqual(ows.audit_tile_grid(clean_tiles, self.catalog, map_label="0xBD"), [])

        # Inject all 6 Phase 4 defect classes into separate copies and verify exact detection.
        def mutated(edits: list[tuple[int, int, int]]) -> set[str]:
            t = [list(r) for r in clean_tiles]
            for x, y, val in edits:
                t[y][x] = val
            return {f["code"] for f in ows.audit_tile_grid(t, self.catalog, map_label="0xTEST")}

        self.assertIn("SAND-TOUCHES-DEEP", mutated([(5, 6, 0x2C3)]))
        self.assertIn("S-COVE-MISSING-B02-B0A", mutated([(14, 23, 0xB10)]))
        self.assertIn("GRASS-SHORE-NO-SAND-BUFFER", mutated([(15, 22, 0xB10)]))
        self.assertIn("GRASS-EDGE-SEAM-MISMATCH", mutated([(7, 12, 0xF6A)]))
        self.assertIn("SHALLOW-SEAM-MISMATCH", mutated([(3, 12, 0x2BC)]))
        self.assertIn("CLIFF-DEAD-END", mutated([(11, 13, 0x034)]))

    def test_overlap_rejection_between_stamps_and_reserved_zones(self) -> None:
        grid = _make_clean_island_grid()
        # Two overlapping oak trees -> OverlapError
        bp_overlap = {
            "name": "overlap_trees",
            "map": "0xBD",
            "biome": "lyra_std",
            "terrain": grid,
            "stamps": [
                {"stamp": "oak_tree_4x4", "x": 11, "y": 11, "label": "oak_a"},
                {"stamp": "oak_tree_4x4", "x": 13, "y": 12, "label": "oak_b"},
            ],
        }
        with self.assertRaises(ows.OverlapError) as ctx:
            ows.sculpt_blueprint(bp_overlap, self.catalog)
        self.assertIn("oak_b", str(ctx.exception))
        self.assertIn("oak_a", str(ctx.exception))

        # Stele overlapping tree -> OverlapError
        bp_stele_tree = {
            "name": "stele_on_tree",
            "map": "0xBD",
            "biome": "lyra_std",
            "terrain": grid,
            "stamps": [
                {"stamp": "oak_tree_4x4", "x": 13, "y": 11, "label": "oak_center"},
                {"stamp": "stele_4x4", "x": 14, "y": 11, "label": "stele"},
            ],
        }
        with self.assertRaises(ows.OverlapError):
            ows.sculpt_blueprint(bp_stele_tree, self.catalog)

        # Tree intruding into reserved NPC zone -> OverlapError
        bp_reserved = {
            "name": "reserved_npc",
            "map": "0xA2",
            "biome": "lyra_std",
            "terrain": grid,
            "reserved_zones": [{"name": "sea_zora_npc", "x": 14, "y": 14, "w": 2, "h": 2}],
            "stamps": [{"stamp": "oak_tree_4x4", "x": 12, "y": 12, "label": "bad_oak"}],
        }
        with self.assertRaises(ows.OverlapError) as ctx2:
            ows.sculpt_blueprint(bp_reserved, self.catalog)
        self.assertIn("sea_zora_npc", str(ctx2.exception))

    def test_clearance_checks_halo_front_plaza_ground_and_reachability(self) -> None:
        grid = _make_clean_island_grid()
        # 1. Oak tree directly adjacent to stele (violating 1-tile breathing-room halo) -> ClearanceError
        bp_tight_halo = {
            "name": "tight_halo",
            "map": "0xBD",
            "biome": "lyra_std",
            "terrain": grid,
            "stamps": [
                {"stamp": "stele_4x4", "x": 14, "y": 11, "label": "stele"},
                {"stamp": "oak_tree_4x4", "x": 10, "y": 11, "label": "crowding_oak"},
            ],
        }
        with self.assertRaises(ows.ClearanceError) as ctx:
            ows.sculpt_blueprint(bp_tight_halo, self.catalog)
        self.assertIn("clearance halo", str(ctx.exception))

        # 2. Rock blocking stele's 4x3 front walkable plaza -> ClearanceError
        bp_blocked_front = {
            "name": "blocked_front",
            "map": "0xBD",
            "biome": "lyra_std",
            "terrain": grid,
            "stamps": [
                {"stamp": "stele_4x4", "x": 14, "y": 11, "label": "stele"},
                {"stamp": "pebble_tuft_1x1", "x": 15, "y": 16, "label": "blocking_rock"},
            ],
        }
        with self.assertRaises(ows.ClearanceError) as ctx2:
            ows.sculpt_blueprint(bp_blocked_front, self.catalog)
        self.assertIn("front walkable clearance", str(ctx2.exception))

        # 3. Oak tree on sand (wrong ground) -> ClearanceError
        bp_bad_ground = {
            "name": "oak_on_sand",
            "map": "0xBD",
            "biome": "lyra_std",
            "terrain": grid,
            "stamps": [{"stamp": "oak_tree_4x4", "x": 7, "y": 7}],
        }
        with self.assertRaises(ows.ClearanceError):
            ows.sculpt_blueprint(bp_bad_ground, self.catalog)

        # 4. Walkable wildflowers in front of stele ARE allowed and clean layout passes!
        bp_clean = {
            "name": "clean_sanctuary",
            "map": "0xBD",
            "biome": "lyra_std",
            "terrain": grid,
            "stamps": [
                {"stamp": "stele_4x4", "x": 14, "y": 11, "label": "stele", "base_tile16": "0x07DC"},
                {"stamp": "oak_tree_4x4", "x": 10, "y": 16, "label": "sw_oak"},
                {"stamp": "wildflowers_1x1", "x": 15, "y": 16, "label": "flower"},
            ],
        }
        plan = ows.sculpt_blueprint(bp_clean, self.catalog)
        self.assertEqual(plan["stats"]["stamps_placed"], 3)
        self.assertTrue(plan["clearance_checks"][0]["beach_reachable"])
        # Verify parameterized base_tile16 wrote 0x07DC..0x07EB row-major
        self.assertEqual(plan["_resolved_grid"][11][14], 0x07DC)
        self.assertEqual(plan["_resolved_grid"][14][17], 0x07EB)

    def test_unreachable_cliff_plateau_without_stairs_rejected(self) -> None:
        # Build a larger grass interior with an 11x11 cliff plateau WITHOUT stairs vs WITH stairs.
        g = _make_clean_island_grid(64, 64)
        rows = [list(r) for r in g]
        for y in range(18, 30):
            for x in range(18, 30):
                rows[y][x] = "c"
        grid_no_stairs = ["".join(r) for r in rows]
        bp_no = {
            "name": "cliff_no_stairs",
            "map": "0xB3",
            "biome": "lyra_std",
            "terrain": grid_no_stairs,
            "stamps": [{"stamp": "stele_4x4", "x": 22, "y": 20, "label": "cliff_stele"}],
        }
        with self.assertRaises(ows.ClearanceError) as ctx:
            ows.sculpt_blueprint(bp_no, self.catalog)
        self.assertIn("unreachable", str(ctx.exception))

        # Add '=' wooden stairs on south cliff wall -> now reachable & passes!
        rows[29][23] = "="
        rows[29][24] = "="
        bp_yes = {
            "name": "cliff_with_stairs",
            "map": "0xB3",
            "biome": "lyra_std",
            "terrain": ["".join(r) for r in rows],
            "stamps": [{"stamp": "stele_4x4", "x": 22, "y": 20, "label": "cliff_stele"}],
        }
        plan = ows.sculpt_blueprint(bp_yes, self.catalog)
        self.assertTrue(plan["clearance_checks"][0]["beach_reachable"])

    def test_border_crumb_clearing_and_preserved_edge(self) -> None:
        grid = _make_clean_island_grid()
        existing = [[0x2C3] * 32 for _ in range(32)]
        # Seed stray border crumbs on north (open) and south (preserved closed edge)
        existing[0][0] = 0x387
        existing[0][1] = 0xC7C
        existing[0][31] = 0xC80
        existing[31][10] = 0xC80
        existing[31][11] = 0xC80

        bp = {
            "name": "crumb_clean_test",
            "map": "0xBD",
            "biome": "lyra_std",
            "preserve_edges": ["south"],
            "clear_border_crumbs": True,
            "terrain": grid,
            "stamps": [],
        }
        plan = ows.sculpt_blueprint(bp, self.catalog, existing_grid=existing, only_changed=True)
        resolved = plan["_resolved_grid"]
        # North crumbs cleared to 0x2C3
        self.assertEqual(resolved[0][0], 0x2C3)
        self.assertEqual(resolved[0][1], 0x2C3)
        self.assertEqual(resolved[0][31], 0x2C3)
        # South preserved closed edge untouched!
        self.assertEqual(resolved[31][10], 0xC80)
        self.assertEqual(resolved[31][11], 0xC80)
        self.assertEqual(plan["stats"]["border_crumbs_cleared"], 3)
        # Verify z3ed overworld-set-tiles schema on emitted changes
        by_xy = {(c["x"], c["y"]): c for c in plan["changes"]}
        self.assertEqual(by_xy[(0, 0)]["before"], "0x0387")
        self.assertEqual(by_xy[(0, 0)]["after"], "0x02C3")
        self.assertNotIn((10, 31), by_xy)

    def test_protected_rom_guard_refuses_live_paths(self) -> None:
        for bad in (
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            Path("/Users/scawful/zelda/projects/oracle-of-secrets/oracle-of-secrets.yazeproj/rom"),
            Path("/Users/scawful/Zelda/DevBuilds/Latest/Oracle - Latest.sfc"),
            Path("/Users/scawful/zelda/devbuilds/latest/oracle - latest.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/roms/oos168.sfc"),
            Path("/Users/scawful/src/hobby/other/ROMS/custom.sfc"),
        ):
            with self.assertRaises(ows.ProtectedRomError, msg=f"Should refuse {bad}"):
                ows.assert_scratch_rom_path(bad)
        # Scratch path passes cleanly
        ows.assert_scratch_rom_path(Path("/tmp/ow_sculpt_scratch_test.sfc"))


class OwReviewSheetTests(unittest.TestCase):
    def test_panel_has_zero_pixel_overlays_on_art(self) -> None:
        # Synthetic deterministic RGB gradient image simulating 512x512 map art
        art = Image.new("RGB", (64, 64))
        for y in range(64):
            for x in range(64):
                art.putpixel((x, y), (x * 4 % 256, y * 4 % 256, (x + y) * 2 % 256))
        header_h = 34
        panel = ors._compose_panel(art, "$BD Test", "2x native", header_h=header_h)
        self.assertEqual(panel.size, (66, header_h + 64 + 2))
        # Crop strictly the embedded art region -> MUST be 100% bit-for-bit identical!
        extracted = panel.crop((1, header_h + 1, 1 + 64, header_h + 1 + 64))
        self.assertEqual(extracted.tobytes(), art.tobytes())

    def test_board_layouts_and_closeup_parser(self) -> None:
        self.assertEqual(ors.parse_map_list("0xBD,A2,AA"), [0xBD, 0xA2, 0xAA])
        cu = ors.parse_closeup_spec("0xBD:8,6,14,14:3")
        self.assertEqual(cu, {"map_id": 0xBD, "x": 8, "y": 6, "w": 14, "h": 14, "scale": 3})

        img_a = Image.new("RGB", (512, 512), (40, 120, 60))
        img_b = Image.new("RGB", (512, 512), (50, 140, 70))
        board = ors.build_review_board(
            after_renders={0xBD: img_b},
            before_renders={0xBD: img_a},
            map_ids=[0xBD],
            scale=1,
            layout="side-by-side",
            closeups=[{"map_id": 0xBD, "x": 10, "y": 10, "w": 8, "h": 8, "scale": 2}],
            badges=[{"label": "VALIDATE PASS 192/192", "status": "pass"}],
        )
        self.assertGreater(board.width, 1024)
        self.assertGreater(board.height, 700)

    def test_audit_tile_grid_catches_invalid_shallow_diagonal_pairs_and_missing_diagonals(self) -> None:
        import json as _json
        cat = _json.loads(lbc.DEFAULT_CATALOG_PATH.read_text())
        for left_t, right_t in (
            (0x2D7, 0x2DC),
            (0xB12, 0xB04),
            (0x2D8, 0x2D8),
            (0x2D7, 0x2D8),
        ):
            grid = [[0x2C3] * 6 for _ in range(6)]
            grid[2][2] = left_t
            grid[2][3] = right_t
            findings = ows.audit_tile_grid(grid, cat)
            self.assertTrue(
                any("invalid adjacent/opposing/shoulder shallow diagonal pair" in str(f) for f in findings),
                f"Expected shallow diagonal pair finding for 0x{left_t:03X}|0x{right_t:03X}, got {findings}",
            )

        # Missing NW diagonal: 0x2D9|0x2BC below 0x2C3|0x2D9
        grid = [[0x2C3] * 6 for _ in range(6)]
        grid[1][3] = 0x2D9
        grid[2][2] = 0x2D9
        grid[2][3] = 0x2BC
        findings = ows.audit_tile_grid(grid, cat)
        self.assertTrue(any("missing NW shallow diagonal" in str(f) for f in findings), findings)


if __name__ == "__main__":
    unittest.main()
