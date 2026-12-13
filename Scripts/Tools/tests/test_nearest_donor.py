#!/usr/bin/env python3
"""Synthetic unit tests for Scripts/Tools/nearest_donor.py (no ROM or z3ed required)."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image

TOOLS_DIR = Path(__file__).resolve().parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import nearest_donor as ND  # noqa: E402


def _const_grid(val: int, dim: int = 64) -> list[list[int]]:
    return [[val & 0xFF] * dim for _ in range(dim)]


def _grid_to_rows(grid: list[list[int]], compact: bool = False) -> list[str]:
    sep = "" if compact else " "
    return [sep.join(f"{v & 0xFF:02X}" for v in row) for row in grid]


def _make_synth_room_payloads(
    room_id: int,
    *,
    room_name: str = "Swamp Palace (Synthetic Test)",
    floor_val: int = 0x00,
    border_val: int = 0x01,
    extra_cells: dict[tuple[int, int], int] | None = None,
    lower_val: int = 0x00,
    doors: list[dict] | None = None,
    objects: list[dict] | None = None,
    bg2_mode: int = 0,
    header_pc: int | None = None,
    compact_hex: bool = False,
) -> tuple[dict, dict]:
    upper = _const_grid(floor_val)
    for i in range(64):
        for b in (0, 1, 62, 63):
            upper[b][i] = border_val
            upper[i][b] = border_val
    for (x, y), val in (extra_cells or {}).items():
        upper[y][x] = val & 0xFF
    lower = _const_grid(lower_val)
    desc: dict = {
        "room_id": f"0x{room_id:03X}",
        "room_name": room_name,
        "properties": {"bg2_mode": bg2_mode},
        "doors": list(doors or []),
        "objects": list(objects or []),
    }
    if header_pc is not None:
        desc["inspection"] = {"room_header_pc": f"0x{header_pc:X}"}
    tt = {
        "room_id": f"0x{room_id:03X}",
        "has_custom_collision": False,
        "layers": [
            {"layer": "upper", "rows": _grid_to_rows(upper, compact=compact_hex)},
            {"layer": "lower", "rows": _grid_to_rows(lower, compact=compact_hex)},
        ],
    }
    return desc, tt


class _FakeOverworldContext:
    """Minimal mock of check_overworld_seams.OverworldContext for unit testing."""

    def __init__(self, tile_word: int, raw_tt_value: int, *, parent_id: int, area_size: int = 0) -> None:
        self.ow_tt = [0x01] * 0x200
        self.ow_tt[tile_word & 0x1FF] = raw_tt_value & 0xFF
        self._tile_word = tile_word
        self._parent_id = parent_id
        self._area_size = area_size
        self.capacity = 0xC0
        self.native_tables = {}

    def parent_and_size(self, map_id: int) -> tuple[int, int]:
        return (self._parent_id, self._area_size)

    def screen_grid(self, map_id: int) -> list[list[int]]:
        return [[0x0010 + ((x + y) & 1) for x in range(32)] for y in range(32)]

    def tile16_words(self, map_id: int, tid: int) -> tuple[int, int, int, int]:
        w = self._tile_word
        return (w, w, w, w)


class NearestDonorUnitTest(unittest.TestCase):
    def test_parse_id_spec_and_weights(self) -> None:
        self.assertEqual(ND.parse_id_spec("0x00-0x02,$10,0x01"), [0, 1, 2, 16])
        with self.assertRaises(ValueError):
            ND.parse_id_spec("0x10-0x05")
        with self.assertRaises(ValueError):
            ND.parse_id_spec("0xFF", min_id=0, max_id=0x9F)
        with self.assertRaises(ValueError):
            ND.parse_id_spec(" , ")

        w = ND.parse_weights("2,1,1")
        self.assertAlmostEqual(w[0], 0.5)
        self.assertAlmostEqual(w[1], 0.25)
        self.assertAlmostEqual(w[2], 0.25)
        for bad in ("1,2", "0,0,0", "-1,2,3", "nan,1,1"):
            with self.assertRaises(ValueError):
                ND.parse_weights(bad)

    def test_tiletype_classifiers_cover_canonical_classes(self) -> None:
        ow_samples = {
            0x00: "walkable",
            0x40: "walkable",
            0x01: "solid",
            0x09: "shallow_water",
            0x08: "deep_water",
            0x28: "ledge",
            0x50: "interactive",
            0x20: "pit",
        }
        for tt, expected in ow_samples.items():
            self.assertEqual(ND.classify_ow_tiletype(tt), expected, f"OW tt=0x{tt:02X}")

        dg_samples = {
            0x00: "walkable",
            0x01: "solid",
            0x20: "pit",
            0x08: "water",
            0x0C: "hazard",
            0x60: "hazard",
            0x50: "interactive",
            0xB2: "interactive",
            0xD4: "interactive",
            0x80: "door",
            0xF0: "door",
            0x1D: "stairs",
            0x30: "stairs",
            0x4B: "stairs",
        }
        for attr, expected in dg_samples.items():
            self.assertEqual(ND.classify_dungeon_tiletype(attr), expected, f"Dungeon attr=0x{attr:02X}")

    def test_spatial_grid_and_histograms_accuracy(self) -> None:
        grid = _const_grid(0x01)  # solid
        # Fill top-left 8x8 macro-cell (gy=0, gx=0) with walkable (0x00)
        for y in range(8):
            for x in range(8):
                grid[y][x] = 0x00
        # Fill bottom-right 8x8 macro-cell (gy=7, gx=7) half deep_water (0x08), half solid (0x01)
        for y in range(56, 60):
            for x in range(56, 64):
                grid[y][x] = 0x08

        res = ND.build_spatial_grid_and_histograms(grid, ND.OW_CLASSES, ND.classify_ow_tiletype)
        self.assertEqual(len(res["grid"]), 64)
        self.assertEqual(len(res["grid"][0]), len(ND.OW_CLASSES))
        # Macro-cell (0, 0) is 100% walkable (index 0)
        self.assertEqual(res["grid"][0][0], 1.0)
        self.assertEqual(res["grid_preview"][0][0], ".")
        # Macro-cell (7, 7) is 50% solid (index 1) and 50% deep_water (index 3)
        br = res["grid"][63]
        self.assertAlmostEqual(br[ND.OW_CLASSES.index("solid")], 0.5)
        self.assertAlmostEqual(br[ND.OW_CLASSES.index("deep_water")], 0.5)
        # Histograms sum to 1.0 and keys are sorted hex
        self.assertEqual(list(res["tile_hist"].keys()), ["0x00", "0x01", "0x08"])
        self.assertAlmostEqual(sum(res["tile_hist"].values()), 1.0, places=4)
        self.assertAlmostEqual(sum(res["class_hist"].values()), 1.0, places=4)

        with self.assertRaises(ValueError):
            ND.build_spatial_grid_and_histograms([[0] * 32 for _ in range(32)], ND.OW_CLASSES, ND.classify_ow_tiletype)

    def test_ow_edge_exits_clearance_and_water_channels(self) -> None:
        grid = _const_grid(0x01)  # all solid perimeter
        # North edge: one 4-tile walkable opening (cols 10..13) + one 1-tile narrow slit (col 40)
        for x in range(10, 14):
            grid[0][x] = 0x00
            grid[1][x] = 0x00
        grid[0][40] = 0x00
        grid[1][40] = 0x00
        # East edge: one 6-tile deep-water channel (rows 20..25)
        for y in range(20, 26):
            grid[y][62] = 0x08
            grid[y][63] = 0x08

        ex = ND.extract_ow_edge_exits(grid)
        self.assertEqual(ex["open_edges"], ["E", "N"])
        # 1-tile slit does NOT count as a >=16px Link-clearance span, only the 4-tile opening does
        self.assertEqual(ex["cardinal_spans"], {"N": 1, "S": 0, "E": 1, "W": 0})
        self.assertAlmostEqual(ex["cardinal_walkable"]["N"], round(5 / 64.0, 6))
        self.assertAlmostEqual(ex["cardinal_water"]["E"], round(6 / 64.0, 6))
        self.assertEqual(ex["cardinal_open"]["S"], 0.0)
        self.assertEqual(ex["cardinal_open"]["W"], 0.0)

    def test_ow_vanilla_extraction_does_not_apply_oracle_overrides(self) -> None:
        # Screen 0x2E + Tile8 char 0x0153 triggers Oracle Swamp deep-water override (0x08)
        # in check_overworld_seams.effective_tile8_type, whereas raw ow_tt[0x153] is walkable (0x00).
        ctx = _FakeOverworldContext(tile_word=0x0153, raw_tt_value=0x00, parent_id=0x2E, area_size=0)

        vanilla_feat = ND.extract_ow_screen_from_context(
            ctx, 0x2E, is_oracle=False, entrances_by_map={0x2E: 1}, exits_by_map={0x2E: 2},
        )
        oracle_feat = ND.extract_ow_screen_from_context(
            ctx, 0x2E, is_oracle=True, entrances_by_map={0x2E: 1}, exits_by_map={0x2E: 2},
        )

        self.assertEqual(vanilla_feat["class_hist"]["walkable"], 1.0)
        self.assertEqual(vanilla_feat["class_hist"]["deep_water"], 0.0)
        self.assertEqual(vanilla_feat["exits"]["entrance_count"], 1)
        self.assertEqual(vanilla_feat["exits"]["exit_count"], 2)
        self.assertFalse(vanilla_feat["is_empty"])

        self.assertEqual(oracle_feat["class_hist"]["deep_water"], 1.0)
        self.assertEqual(oracle_feat["class_hist"]["walkable"], 0.0)

        # Quadrant label verification for Large (2x2), Wide (2x1), Tall (1x2), Small (1x1)
        self.assertEqual(ND.quadrant_label(0x23, 0x23, 1), "NW")
        self.assertEqual(ND.quadrant_label(0x24, 0x23, 1), "NE")
        self.assertEqual(ND.quadrant_label(0x2B, 0x23, 1), "SW")
        self.assertEqual(ND.quadrant_label(0x2C, 0x23, 1), "SE")
        self.assertEqual(ND.quadrant_label(0x11, 0x10, 2), "E")
        self.assertEqual(ND.quadrant_label(0x18, 0x10, 3), "S")
        self.assertEqual(ND.quadrant_label(0x2D, 0x2D, 0), "single")

    def test_dungeon_room_extraction_doors_holewarp_bg2_and_custom_collision(self) -> None:
        # North open border on half 'a' (cols 10..15), pit patch, and a staircase cell
        extra = {}
        for x in range(10, 16):
            extra[(x, 0)] = 0x00
            extra[(x, 1)] = 0x00
        for y in range(20, 24):
            for x in range(20, 24):
                extra[(x, y)] = 0x20  # pit
        extra[(30, 30)] = 0x1D  # staircase

        doors = [
            {"direction": "North", "position": 2, "type_id": "0x00"},  # outer normal
            {"direction": "East", "position": 7, "type_id": "0x1C"},   # outer small key
            {"direction": "South", "position": 6, "type_id": "0x18"},  # outer shutter
            {"direction": "South", "position": 7, "type_id": "0x04"},  # exit marker
            {"direction": "West", "position": 8, "type_id": "0x00"},   # internal (West outer is pos < 6)
        ]
        objects = [
            {"object_id": "0x12D"},  # inter-room staircase
            {"object_id": "0x131"},  # intra-room staircase
        ]
        desc, tt = _make_synth_room_payloads(
            0x036,
            room_name="Swamp Palace (Main Hub)",
            extra_cells=extra,
            lower_val=0x08,  # non-trivial BG2
            doors=doors,
            objects=objects,
            bg2_mode=0,
            header_pc=0x100,
            compact_hex=True,
        )
        raw_rom = bytearray(0x200)
        raw_rom[0x100 + 9] = 0x45  # holewarp -> room 0x45

        # Custom collision overlay: minecart track 0xB0 on upper (10,10) and water 0x08 on lower (5,0)
        custom_tiles = [
            [10 * 64 + 10, 0xB0],
            [4096 + 5, 0x08],
            [-1, 0xFF],  # ignored malformed index
        ]
        feat = ND.extract_dungeon_room_features(
            0x036, desc, tt, custom_tiles=custom_tiles, raw_rom=bytes(raw_rom), is_oracle=False,
        )

        self.assertEqual(feat["dungeon"], "swamp_palace")
        self.assertEqual(feat["tier"], "mid")
        self.assertFalse(feat["is_empty"])
        self.assertIn("0xB0", feat["tile_hist"])
        self.assertGreater(feat["class_hist"]["interactive"], 0.0)
        self.assertGreater(feat["class_hist"]["pit"], 0.0)

        ex = feat["exits"]
        self.assertEqual(ex["outer_doors"], {"N": 1, "S": 1, "E": 1, "W": 0})
        self.assertGreaterEqual(ex["open_borders"]["N"], 1)
        self.assertEqual(ex["open_edges"], ["E", "N", "S"])
        self.assertEqual(ex["normal_doors"], 1)
        self.assertEqual(ex["locked_doors"], 1)
        self.assertEqual(ex["shutter_doors"], 1)
        self.assertEqual(ex["exit_doors"], 1)
        self.assertEqual(ex["internal_doors"], 1)
        self.assertEqual(ex["interroom_stairs"], 1)
        self.assertEqual(ex["intraroom_stairs"], 1)
        self.assertTrue(ex["has_holewarp"])
        self.assertTrue(ex["bg2_active"])

        # Self-referencing holewarp (holewarp == room_id) must not count as active drop
        raw_rom[0x100 + 9] = 0x36
        feat_self_hw = ND.extract_dungeon_room_features(0x036, desc, tt, raw_rom=bytes(raw_rom), is_oracle=False)
        self.assertFalse(feat_self_hw["exits"]["has_holewarp"])

        # Unused vanilla room classification
        empty_desc, empty_tt = _make_synth_room_payloads(0x0FF, room_name="Empty Room", floor_val=0x01)
        empty_feat = ND.extract_dungeon_room_features(0x0FF, empty_desc, empty_tt, is_oracle=False)
        self.assertTrue(empty_feat["is_empty"])
        self.assertEqual(empty_feat["dungeon"], "unused_or_special")
        self.assertEqual(empty_feat["tier"], "non_dungeon")

    def test_distance_metric_invariants_and_cross_kind_guard(self) -> None:
        g_open = _const_grid(0x00)
        g_water = _const_grid(0x08)
        ow_a = ND.extract_ow_screen_features(0x10, g_open, entrance_count=2, exit_count=1, unique_tile16_count=12)
        ow_b = ND.extract_ow_screen_features(0x11, g_water, entrance_count=0, exit_count=0, unique_tile16_count=12)

        self_d = ND.compute_distance(ow_a, ow_a)
        self.assertEqual(self_d["total"], 0.0)
        self.assertEqual(self_d["grid"], 0.0)
        self.assertEqual(self_d["tile_hist"], 0.0)
        self.assertEqual(self_d["exits"], 0.0)

        ab = ND.compute_distance(ow_a, ow_b)
        ba = ND.compute_distance(ow_b, ow_a)
        self.assertEqual(ab, ba)
        for val in ab.values():
            self.assertGreaterEqual(val, 0.0)
            self.assertLessEqual(val, 1.0)
        self.assertGreater(ab["total"], 0.5)

        grid_only = ND.compute_distance(ow_a, ow_b, weights=(1.0, 0.0, 0.0))
        self.assertEqual(grid_only["total"], grid_only["grid"])

        desc, tt = _make_synth_room_payloads(0x028, room_name="Swamp Palace (Entrance)")
        rm = ND.extract_dungeon_room_features(0x028, desc, tt, is_oracle=False)
        self.assertEqual(ND.compute_distance(rm, rm)["total"], 0.0)
        with self.assertRaises(ValueError):
            ND.compute_distance(ow_a, rm)

    def test_rank_donors_determinism_filters_and_tie_break(self) -> None:
        g_target = _const_grid(0x00)
        for y in range(32):
            for x in range(32):
                g_target[y][x] = 0x01

        g_close = [row[:] for row in g_target]
        for x in range(8):
            g_close[40][x] = 0x08

        g_far = _const_grid(0x08)
        g_empty = _const_grid(0x01)

        query = ND.extract_ow_screen_features(0x23, g_target, entrance_count=1, unique_tile16_count=20, name="Wayward")
        pool = [
            ND.extract_ow_screen_features(0x58, g_far, unique_tile16_count=10),       # Dark World, far
            ND.extract_ow_screen_features(0x15, g_close, entrance_count=1, unique_tile16_count=10),  # tie higher ID
            ND.extract_ow_screen_features(0x09, g_close, entrance_count=1, unique_tile16_count=10),  # tie lower ID
            ND.extract_ow_screen_features(0x18, g_target, entrance_count=1, unique_tile16_count=10), # exact match
            ND.extract_ow_screen_features(0x82, g_empty, unique_tile16_count=1),     # empty special
        ]

        top = ND.rank_donors(query, pool, top_k=3)
        self.assertEqual([m["id"] for m in top], [0x18, 0x09, 0x15])
        self.assertEqual(top[0]["distance"], 0.0)
        self.assertEqual(top[1]["distance"], top[2]["distance"])

        # Empty screen excluded by default, included when include_unused=True
        all_no_empty = ND.rank_donors(query, pool, top_k=10, include_unused=False)
        self.assertNotIn(0x82, [m["id"] for m in all_no_empty])
        all_with_empty = ND.rank_donors(query, pool, top_k=10, include_unused=True)
        self.assertIn(0x82, [m["id"] for m in all_with_empty])

        # World filter
        dw_only = ND.rank_donors(query, pool, top_k=5, world_filter="dark_world")
        self.assertEqual([m["id"] for m in dw_only], [0x58])

        # Dungeon / tier filters
        d1, t1 = _make_synth_room_payloads(0x028, room_name="Swamp Palace (Entrance)")
        d2, t2 = _make_synth_room_payloads(0x0C9, room_name="Eastern Palace (Entrance)")
        r1 = ND.extract_dungeon_room_features(0x028, d1, t1)
        r2 = ND.extract_dungeon_room_features(0x0C9, d2, t2)
        self.assertEqual([m["id"] for m in ND.rank_donors(r1, [r1, r2], dungeon_filter="eastern_palace")], [0x0C9])
        self.assertEqual([m["id"] for m in ND.rank_donors(r1, [r1, r2], tier_filter="mid")], [0x028])

    def test_deterministic_index_build_parallel_shuffle_and_cache(self) -> None:
        ow_grids = {
            0x00: _const_grid(0x00),
            0x02: _const_grid(0x01),
            0x18: _const_grid(0x08),
        }
        room_specs = {
            0x00E: ("Ice Palace (Entrance)", 0x00),
            0x028: ("Swamp Palace (Entrance)", 0x08),
            0x04A: ("Palace of Darkness (Entrance)", 0x00),
            0x0C9: ("Eastern Palace (Entrance)", 0x00),
        }

        def ow_ext(mid: int) -> dict:
            return ND.extract_ow_screen_features(mid, ow_grids[mid], unique_tile16_count=10)

        def make_fetcher(reverse_delay: bool):
            def fetch(rid: int):
                # Force opposite completion order across threads to prove deterministic output sorting
                delay = (0.004 if (rid < 0x40) ^ reverse_delay else 0.0005)
                time.sleep(delay)
                name, fl = room_specs[rid]
                return _make_synth_room_payloads(rid, room_name=name, floor_val=fl)
            return fetch

        idx_a = ND.build_index_from_extractors(
            vanilla_rom_name="zelda3.sfc",
            vanilla_rom_sha256="a" * 64,
            vanilla_rom_size=0x100000,
            ow_ids=[0x18, 0x00, 0x02],
            room_ids=[0x0C9, 0x00E, 0x04A, 0x028],
            ow_extractor=ow_ext,
            room_fetcher=make_fetcher(False),
            jobs=4,
        )
        idx_b = ND.build_index_from_extractors(
            vanilla_rom_name="zelda3.sfc",
            vanilla_rom_sha256="a" * 64,
            vanilla_rom_size=0x100000,
            ow_ids=[0x02, 0x18, 0x00],
            room_ids=[0x028, 0x04A, 0x00E, 0x0C9],
            ow_extractor=ow_ext,
            room_fetcher=make_fetcher(True),
            jobs=4,
        )

        with tempfile.TemporaryDirectory(prefix="oos_nd_test_") as tmp:
            p_a = ND.save_index(idx_a, Path(tmp) / "a.json")
            p_b = ND.save_index(idx_b, Path(tmp) / "b.json")
            bytes_a = p_a.read_bytes()
            bytes_b = p_b.read_bytes()
            self.assertEqual(bytes_a, bytes_b)
            self.assertEqual(hashlib.sha256(bytes_a).hexdigest(), hashlib.sha256(bytes_b).hexdigest())

            loaded = ND.load_index(p_a)
            self.assertEqual([e["id"] for e in loaded["overworld"]], [0x00, 0x02, 0x18])
            self.assertEqual([e["id"] for e in loaded["rooms"]], [0x00E, 0x028, 0x04A, 0x0C9])
            self.assertTrue(
                ND._index_matches_cache(
                    loaded,
                    vanilla_sha256="a" * 64,
                    ow_ids=[0x00, 0x02, 0x18],
                    room_ids=[0x00E, 0x028, 0x04A, 0x0C9],
                )
            )
            self.assertFalse(
                ND._index_matches_cache(
                    loaded,
                    vanilla_sha256="b" * 64,
                    ow_ids=[0x00, 0x02, 0x18],
                    room_ids=[0x00E, 0x028, 0x04A, 0x0C9],
                )
            )

            # Schema version guard
            bad_path = Path(tmp) / "bad.json"
            bad_payload = dict(loaded, schema_version=999)
            bad_path.write_text(json.dumps(bad_payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "schema mismatch"):
                ND.load_index(bad_path)

    def test_build_render_plan_and_compose_comparison_sheet(self) -> None:
        # 1. OW render plan (NE quadrant of Large parent 0x23 -> crop [512, 0, 1024, 512])
        q_ow = ND.extract_ow_screen_features(
            0x24, _const_grid(0x00), parent_id=0x23, area_size=1, unique_tile16_count=10, name="Wayward NE",
        )
        d_ow = ND.extract_ow_screen_features(
            0x19, _const_grid(0x00), parent_id=0x18, area_size=1, unique_tile16_count=10,
        )
        matches_ow = ND.rank_donors(q_ow, [d_ow], top_k=1)

        ow_plan = ND.build_render_plan(
            q_ow,
            matches_ow,
            oracle_rom=Path("/tmp/oracle.sfc"),
            vanilla_rom=Path("/tmp/zelda3.sfc"),
            out_dir=Path("/tmp/panels"),
            project_context=Path("/tmp/project.yaze"),
            z3ed_bin=Path("/usr/local/bin/z3ed"),
        )
        self.assertEqual(len(ow_plan), 2)
        self.assertEqual(ow_plan[0]["argv"][:2], ["oracle-render", "overworld-render"])
        self.assertIn("--screen=0x23", ow_plan[0]["argv"])
        self.assertIn("--project-context=/tmp/project.yaze", ow_plan[0]["argv"])
        self.assertTrue(any(a.startswith("--out=") for a in ow_plan[0]["argv"]))
        self.assertEqual(ow_plan[0]["crop_box"], [512, 0, 1024, 512])

        self.assertEqual(ow_plan[1]["argv"][:2], ["/usr/local/bin/z3ed", "overworld-render"])
        self.assertIn("--screen=0x18", ow_plan[1]["argv"])
        self.assertFalse(any(a.startswith("--project-context=") for a in ow_plan[1]["argv"]))
        self.assertEqual(ow_plan[1]["crop_box"], [512, 0, 1024, 512])

        # 2. Dungeon render plan (--output=, --graphics-entrance, --compiled-build-receipt, --z3ed)
        desc, tt = _make_synth_room_payloads(0x04A, room_name="Mushroom Grotto - Entrance")
        q_rm = ND.extract_dungeon_room_features(0x04A, desc, tt, is_oracle=True, name_override="Mushroom Grotto")
        d_desc, d_tt = _make_synth_room_payloads(0x0C9, room_name="Eastern Palace (Entrance)")
        d_rm = ND.extract_dungeon_room_features(0x0C9, d_desc, d_tt, is_oracle=False)
        matches_rm = ND.rank_donors(q_rm, [d_rm], top_k=1)

        rm_plan = ND.build_render_plan(
            q_rm,
            matches_rm,
            oracle_rom=Path("/tmp/oracle.sfc"),
            vanilla_rom=Path("/tmp/zelda3.sfc"),
            out_dir=Path("/tmp/panels"),
            project_context=Path("/tmp/project.yaze"),
            compiled_receipt=Path("/tmp/build_receipt.json"),
            graphics_entrance=0x26,
            z3ed_bin=Path("/usr/local/bin/z3ed"),
            oracle_z3ed=Path("/usr/local/bin/z3ed"),
        )
        self.assertEqual(rm_plan[0]["argv"][:2], ["oracle-render", "dungeon-render"])
        self.assertIn("--room=0x04A", rm_plan[0]["argv"])
        self.assertIn("--graphics-entrance=0x26", rm_plan[0]["argv"])
        self.assertIn("--compiled-build-receipt=/tmp/build_receipt.json", rm_plan[0]["argv"])
        self.assertIn("--z3ed=/usr/local/bin/z3ed", rm_plan[0]["argv"])
        self.assertTrue(any(a.startswith("--output=") for a in rm_plan[0]["argv"]))
        self.assertFalse(any(a.startswith("--out=") for a in rm_plan[0]["argv"]))
        self.assertEqual(rm_plan[1]["argv"][:2], ["/usr/local/bin/z3ed", "dungeon-render"])
        self.assertTrue(any(a.startswith("--output=") for a in rm_plan[1]["argv"]))

        # 3. Sheet composition at >=2x (512 -> 1024px per panel, 4-panel grid & strip, ROM-font headers)
        with tempfile.TemporaryDirectory(prefix="oos_nd_sheet_test_") as tmp:
            imgs = [
                Image.new("RGB", (512, 512), col)
                for col in ((40, 120, 60), (60, 100, 150), (140, 90, 50), (110, 70, 120))
            ]
            panels = [
                (imgs[0], ND._format_panel_captions(q_ow, None), True),
                (imgs[1], ND._format_panel_captions(q_ow, matches_ow[0]), False),
                (imgs[2], ND._format_panel_captions(q_ow, matches_ow[0]), False),
                (imgs[3], ND._format_panel_captions(q_ow, matches_ow[0]), False),
            ]
            grid_png = ND.compose_comparison_sheet(panels, Path(tmp) / "grid.png", scale=2, layout="grid")
            strip_png = ND.compose_comparison_sheet(panels, Path(tmp) / "strip.png", scale=2, layout="strip")

            with Image.open(grid_png) as g_im:
                self.assertGreater(g_im.width, 2048)
                self.assertGreater(g_im.height, 2048)
                # Verify white ROM-font glyph pixels were rendered in panel 0 header bar
                header_crop = g_im.crop((16, 16, 600, 90))
                has_white_glyph = any(px == (255, 255, 255) for px in header_crop.getdata())
                self.assertTrue(has_white_glyph)

            with Image.open(strip_png) as s_im:
                self.assertGreater(s_im.width, 4096)
                self.assertLess(s_im.height, 1300)

    def test_cli_query_end_to_end_mocked_and_arg_errors(self) -> None:
        # Missing / conflicting --ow and --room
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm_miss:
                ND.main(["query"])
            self.assertNotEqual(cm_miss.exception.code, 0)
            with self.assertRaises(SystemExit) as cm_both:
                ND.main(["query", "--ow", "0x23", "--room", "0x04A"])
            self.assertNotEqual(cm_both.exception.code, 0)

        with tempfile.TemporaryDirectory(prefix="oos_nd_cli_test_") as tmp:
            tmp_dir = Path(tmp)
            fake_oracle = tmp_dir / "oracle.sfc"
            fake_vanilla = tmp_dir / "zelda3.sfc"
            fake_oracle.write_bytes(b"\x00" * 64)
            fake_vanilla.write_bytes(b"\x00" * 64)

            q_feat = ND.extract_ow_screen_features(0x23, _const_grid(0x00), unique_tile16_count=15, name="Wayward")
            donors = [
                ND.extract_ow_screen_features(0x18, _const_grid(0x00), unique_tile16_count=15),
                ND.extract_ow_screen_features(0x2B, _const_grid(0x01), unique_tile16_count=15),
                ND.extract_ow_screen_features(0x35, _const_grid(0x08), unique_tile16_count=15),
                ND.extract_ow_screen_features(0x58, _const_grid(0x09), unique_tile16_count=15),
            ]
            idx = {
                "schema_version": ND.SCHEMA_VERSION,
                "grid_dim": ND.GRID_DIM,
                "ow_classes": list(ND.OW_CLASSES),
                "dungeon_classes": list(ND.DUNGEON_CLASSES),
                "meta": {
                    "vanilla_rom_name": "zelda3.sfc",
                    "vanilla_rom_sha256": "f" * 64,
                    "vanilla_rom_size": 0x100000,
                    "ow_count": len(donors),
                    "ow_non_empty_count": len(donors),
                    "room_count": 0,
                    "room_non_empty_count": 0,
                },
                "overworld": donors,
                "rooms": [],
            }
            idx_path = ND.save_index(idx, tmp_dir / "index.json")
            out_json = tmp_dir / "report.json"

            buf = io.StringIO()
            with (
                patch.object(ND, "extract_query_target", return_value=q_feat),
                contextlib.redirect_stdout(buf),
            ):
                rc = ND.main([
                    "query",
                    "--ow", "0x23",
                    "--rom", str(fake_oracle),
                    "--vanilla-rom", str(fake_vanilla),
                    "--index", str(idx_path),
                    "--print-render-commands",
                    "--out-json", str(out_json),
                    "--json",
                ])

            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload, json.loads(out_json.read_text(encoding="utf-8")))
            self.assertEqual(payload["query"]["id"], 0x23)
            self.assertEqual(len(payload["matches"]), 3)
            self.assertEqual(payload["matches"][0]["id"], 0x18)
            self.assertEqual(payload["matches"][0]["distance"], 0.0)
            self.assertEqual(len(payload["render_commands"]), 4)
            self.assertEqual(
                [step["role"] for step in payload["render_commands"]],
                ["target", "donor_1", "donor_2", "donor_3"],
            )
            rendered_text = ND.format_query_text(payload)
            self.assertIn("Top 3 vanilla ALTTP donors:", rendered_text)
            self.assertIn("[target]", rendered_text)
            self.assertIn("[donor_1]", rendered_text)

    def test_default_cache_dir_is_outside_repo_and_honors_xdg(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos_nd_xdg_") as tmp:
            with patch.dict(ND.os.environ, {"XDG_CACHE_HOME": tmp}, clear=False):
                cdir = ND.default_cache_dir()
                self.assertEqual(cdir, Path(tmp) / "oracle-of-secrets" / "nearest_donor")
                idx_p = ND.default_index_path("abcdef0123456789" * 4)
                self.assertEqual(idx_p, cdir / "vanilla_abcdef012345.json")
                self.assertNotIn(ND.ROOT, idx_p.resolve().parents)


if __name__ == "__main__":
    unittest.main()
