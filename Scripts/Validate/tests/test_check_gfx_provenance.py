"""Unit tests for Scripts/Validate/check_gfx_provenance.py (synthetic fixtures, no ROM needed)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import warnings

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
for _rel in ("Scripts/Validate", "Scripts/Generate"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_gfx_provenance as gp  # noqa: E402
import sheet_codec  # noqa: E402


def _sha(ch: str = "a") -> str:
    return ch * 64


def _make_manifest(sheets: list[dict]) -> dict:
    return {
        "schema": gp.SCHEMA_ID,
        "schema_version": 1,
        "classes": list(gp.VALID_CLASSES),
        "sources_indexed": list(gp.SOURCE_MANIFESTS),
        "sheets": sheets,
    }


def _make_grid_with_tiles(tile_map: dict[int, list[list[int]]]) -> list[list[int]]:
    grid = [[0] * 128 for _ in range(32)]
    for tidx, tile8 in tile_map.items():
        tx, ty = (tidx % 16) * 8, (tidx // 16) * 8
        for y in range(8):
            for x in range(8):
                grid[ty + y][tx + x] = tile8[y][x]
    return grid


def _remap_tile(tile8: list[list[int]], mapping: dict[int, int]) -> list[list[int]]:
    return [[mapping.get(v, v) for v in row] for row in tile8]


def _hflip_tile(tile8: list[list[int]]) -> list[list[int]]:
    return [list(reversed(row)) for row in tile8]


class TestCheckGfxProvenance(unittest.TestCase):
    def test_valid_manifest_and_counts(self) -> None:
        manifest = _make_manifest(
            [
                {
                    "id": "oosg:0xE3:w0",
                    "sheet_kind": "oosg_global",
                    "global_sheet": "0xE3",
                    "sprite_sheet": None,
                    "worlds": [0],
                    "flag": None,
                    "source_manifest": "Data/graphics/source_sprite_sheets.json",
                    "source_file": "Data/graphics/docks/docks_gE3_slot6.txt",
                    "source_sha256": _sha("1"),
                    "bpp": 3,
                    "tile_count": 64,
                    "ranges": [
                        {
                            "start": "0x00",
                            "end": "0x0F",
                            "class": "donor",
                            "donor": {
                                "file": "Data/graphics/donor.png",
                                "sha256": _sha("2"),
                                "rect": [0, 0, 128, 8],
                                "palette_map": {"0": 0, "1": 1, "2": 2},
                                "hflip": False,
                                "vflip": False,
                            },
                        },
                        {
                            "start": "0x10",
                            "end": "0x17",
                            "class": "vanilla",
                            "vanilla": {
                                "sheet": "0x3A",
                                "vanilla_rom_sha256": _sha("3"),
                                "match_method": "exact",
                                "source_tiles": [f"0x{i:02X}" for i in range(0x10, 0x18)],
                            },
                        },
                        {
                            "start": "0x18",
                            "end": "0x1B",
                            "class": "custom_approved",
                            "approval": {"ref": "scawful 2026-12-07 test ruling"},
                        },
                        {
                            "start": "0x1C",
                            "end": "0x2F",
                            "class": "unknown",
                            "note": "Pending scan",
                        },
                        {
                            "start": "0x30",
                            "end": "0x3F",
                            "class": "unknown",
                            "blank": True,
                            "note": "Blank slots",
                        },
                    ],
                }
            ]
        )
        errors = gp.validate_manifest(manifest)
        self.assertEqual(errors, [])
        counts = gp.compute_counts(manifest)
        t = counts["totals"]
        self.assertEqual(t["sheet_count"], 1)
        self.assertEqual(t["total_tiles"], 64)
        self.assertEqual(t["donor"], 16)
        self.assertEqual(t["vanilla"], 8)
        self.assertEqual(t["custom_approved"], 4)
        self.assertEqual(t["unknown"], 36)
        self.assertEqual(t["unknown_blank"], 16)
        self.assertEqual(t["unknown_nonblank"], 20)

    def test_schema_rejects_guesses_overlaps_and_gaps(self) -> None:
        bad = _make_manifest(
            [
                {
                    "id": "bad:class",
                    "bpp": 3,
                    "tile_count": 64,
                    "ranges": [{"start": "0x00", "end": "0x3F", "class": "guessed"}],
                },
                {
                    "id": "bad:donor",
                    "bpp": 3,
                    "tile_count": 64,
                    "ranges": [
                        {
                            "start": "0x00",
                            "end": "0x3F",
                            "class": "donor",
                            "donor": {
                                "file": "",
                                "sha256": "not-a-sha",
                                "rect": [0, 0, -8, 8],
                                "palette_map": {},
                            },
                        }
                    ],
                },
                {
                    "id": "bad:vanilla",
                    "bpp": 3,
                    "tile_count": 64,
                    "ranges": [
                        {
                            "start": "0x00",
                            "end": "0x3F",
                            "class": "vanilla",
                            "vanilla": {
                                "sheet": "0xDF",
                                "vanilla_rom_sha256": "short",
                                "match_method": "guess",
                            },
                        }
                    ],
                },
                {
                    "id": "bad:approved",
                    "bpp": 3,
                    "tile_count": 64,
                    "ranges": [
                        {"start": "0x00", "end": "0x3F", "class": "custom_approved", "approval": {}}
                    ],
                },
                {
                    "id": "bad:overlap_and_gap",
                    "bpp": 3,
                    "tile_count": 64,
                    "ranges": [
                        {"start": "0x00", "end": "0x10", "class": "unknown"},
                        {"start": "0x10", "end": "0x3E", "class": "unknown"},
                    ],
                },
                {
                    "id": "bad:approved",
                    "bpp": 3,
                    "tile_count": 64,
                    "ranges": [{"start": "0x00", "end": "0x3F", "class": "unknown"}],
                },
            ]
        )
        errors = gp.validate_manifest(bad)
        joined = "\n".join(errors)
        self.assertIn("invalid class", joined)
        self.assertIn("donor.file", joined)
        self.assertIn("donor.sha256", joined)
        self.assertIn("donor.rect", joined)
        self.assertIn("donor.palette_map", joined)
        self.assertIn("vanilla.sheet", joined)
        self.assertIn("approval.ref", joined)
        self.assertIn("overlaps prior range", joined)
        self.assertIn("incomplete Tile8 coverage", joined)
        self.assertIn("duplicate sheet id", joined)

    def test_manifest_sync_with_source_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gfx = root / "Data/graphics"
            gfx.mkdir(parents=True)
            (gfx / "source_sprite_sheets.json").write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "sheets": [
                            {
                                "sprite_sheet": "0x0F",
                                "source": "spr0f.txt",
                                "base_sha256": _sha("a"),
                            },
                            {
                                "global_sheet": "0xEA",
                                "worlds": [3],
                                "flag": "ENABLE_SKY_ROOM_SKY",
                                "source": "sky_tower/sky-clouds-EA.txt",
                                "decoded_sha256": _sha("b"),
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (gfx / "dungeon_bg_sheets.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "sheets": [{"global_sheet": "0x0E", "base_sha256": _sha("c")}],
                        "patches": [],
                    }
                ),
                encoding="utf-8",
            )
            (gfx / "snowpeak_sheet.json").write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "sheets": [
                            {
                                "global_sheet": "0xDF",
                                "worlds": [0],
                                "source": "snowpeak_sheet37.txt",
                                "decoded_sha256": _sha("d"),
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            expected = gp.load_expected_sheets(root)
            sheets = []
            for sid, meta in sorted(expected.items()):
                entry = dict(meta)
                entry["ranges"] = [{"start": "0x00", "end": "0x3F", "class": "unknown"}]
                sheets.append(entry)
            manifest = _make_manifest(sheets)
            self.assertEqual(gp.check_manifest_sync(manifest, root), [])

            # Corrupt hash + drop one sheet + add one stale sheet
            bad_sheets = [dict(s) for s in sheets if s["id"] != "dungeon_bg:0x0E"]
            bad_sheets[0]["source_sha256"] = _sha("f")
            bad_sheets.append(
                {
                    "id": "oosg:0xFE:w0",
                    "source_manifest": "Data/graphics/source_sprite_sheets.json",
                    "source_file": "Data/graphics/removed.txt",
                    "source_sha256": _sha("e"),
                    "ranges": [{"start": "0x00", "end": "0x3F", "class": "unknown"}],
                }
            )
            sync_errs = gp.check_manifest_sync(_make_manifest(bad_sheets), root)
            joined = "\n".join(sync_errs)
            self.assertIn("missing sheet 'dungeon_bg:0x0E'", joined)
            self.assertIn("stale source_sha256", joined)
            self.assertIn("stale sheet 'oosg:0xFE:w0'", joined)

    def test_ratchet_allows_progress_and_blocks_regressions(self) -> None:
        def _sheet(sid: str, unknown_count: int) -> dict:
            ranges = []
            if unknown_count < 64:
                ranges.append(
                    {
                        "start": "0x00",
                        "end": gp.fmt_hex_byte(63 - unknown_count),
                        "class": "custom_approved",
                        "approval": {"ref": "scawful test"},
                    }
                )
            if unknown_count > 0:
                ranges.append(
                    {
                        "start": gp.fmt_hex_byte(64 - unknown_count),
                        "end": "0x3F",
                        "class": "unknown",
                    }
                )
            return {"id": sid, "bpp": 3, "tile_count": 64, "ranges": ranges}

        base_manifest = _make_manifest([_sheet("s:a", 40), _sheet("s:b", 20)])
        baseline = gp.build_baseline(gp.compute_counts(base_manifest))

        # Unchanged -> PASS
        r_same = gp.evaluate_ratchet(gp.compute_counts(base_manifest), baseline)
        self.assertTrue(r_same["ok"])
        self.assertEqual(r_same["resolved_unknown"], 0)

        # Improved -> PASS + resolved_unknown
        improved = _make_manifest([_sheet("s:a", 30), _sheet("s:b", 20)])
        r_imp = gp.evaluate_ratchet(gp.compute_counts(improved), baseline)
        self.assertTrue(r_imp["ok"])
        self.assertEqual(r_imp["resolved_unknown"], 10)
        self.assertEqual(len(r_imp["improved_sheets"]), 1)

        # Net-zero trade where s:b regresses -> FAIL per-sheet ratchet
        traded = _make_manifest([_sheet("s:a", 36), _sheet("s:b", 24)])
        r_trade = gp.evaluate_ratchet(gp.compute_counts(traded), baseline)
        self.assertFalse(r_trade["ok"])
        self.assertTrue(
            any(v["code"] == "SHEET_UNKNOWN_REGRESSION" and v["sheet"] == "s:b" for v in r_trade["violations"])
        )

        # New sheet with unknown > 0 -> FAIL
        new_bad = _make_manifest([_sheet("s:a", 40), _sheet("s:b", 20), _sheet("s:c", 5)])
        r_new_bad = gp.evaluate_ratchet(gp.compute_counts(new_bad), baseline)
        self.assertFalse(r_new_bad["ok"])
        self.assertTrue(
            any(v["code"] == "NEW_SHEET_UNKNOWN" and v["sheet"] == "s:c" for v in r_new_bad["violations"])
        )

        # New sheet with unknown == 0 -> PASS
        new_ok = _make_manifest([_sheet("s:a", 40), _sheet("s:b", 20), _sheet("s:c", 0)])
        r_new_ok = gp.evaluate_ratchet(gp.compute_counts(new_ok), baseline)
        self.assertTrue(r_new_ok["ok"])

    def test_populate_literal_donor_bijection_flip_and_guards(self) -> None:
        tile_a = [
            [1, 1, 1, 1, 1, 1, 1, 1],
            [1, 2, 2, 2, 2, 0, 0, 0],
            [1, 2, 3, 3, 0, 0, 0, 0],
            [1, 2, 3, 0, 0, 0, 0, 0],
            [1, 0, 0, 0, 0, 0, 0, 0],
            [1, 0, 0, 0, 0, 0, 0, 0],
            [1, 0, 0, 0, 0, 0, 0, 0],
            [1, 0, 0, 0, 0, 0, 0, 0],
        ]
        tile_b = [
            [0, 0, 0, 1, 1, 1, 1, 1],
            [0, 0, 2, 2, 1, 1, 1, 1],
            [0, 3, 3, 2, 2, 0, 0, 0],
            [3, 3, 0, 0, 0, 0, 0, 0],
            [3, 3, 0, 0, 0, 0, 0, 0],
            [3, 3, 0, 0, 0, 0, 0, 0],
            [3, 3, 0, 0, 0, 0, 0, 0],
            [3, 3, 0, 0, 0, 0, 0, 0],
        ]
        tile_c = [
            [1, 0, 0, 0, 0, 0, 0, 0],
            [1, 2, 0, 0, 0, 0, 0, 0],
            [1, 2, 3, 0, 0, 0, 0, 0],
            [1, 2, 3, 3, 3, 3, 3, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
        ]
        solid_tile = [[7] * 8 for _ in range(8)]
        novel_tile = [[1 if (x + y) % 2 == 0 else 2 for x in range(8)] for y in range(8)]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gfx = root / "Data/graphics"
            gfx.mkdir(parents=True)

            # Synthetic indexed donor PNG with 128x32 tile canvas + 8px Yaze 16-swatch palette strip
            donor_px = [0] * (128 * 40)
            for tx_idx, tile8 in ((0, tile_a), (1, tile_b), (2, tile_c), (3, [[3] * 8 for _ in range(8)])):
                for y in range(8):
                    for x in range(8):
                        donor_px[y * 128 + (tx_idx * 8 + x)] = tile8[y][x]
            # Bottom 8px Yaze palette strip (swatches 0..15)
            for y in range(32, 40):
                for c in range(16):
                    for x in range(8):
                        donor_px[y * 128 + (c * 8 + x)] = c
            donor_im = Image.new("P", (128, 40))
            donor_im.putpalette([i for i in range(256) for _ in range(3)])
            donor_im.putdata(donor_px)
            donor_path = gfx / "synthetic_donor.png"
            donor_im.save(donor_path)
            donor_sha = hashlib.sha256(donor_path.read_bytes()).hexdigest()

            # Synthetic 3bpp text sheet
            remap_ab = {0: 0, 1: 5, 2: 6, 3: 7}
            remap_c = {0: 0, 1: 4, 2: 5, 3: 6}
            sheet_grid = _make_grid_with_tiles(
                {
                    0x00: _remap_tile(tile_a, remap_ab),
                    0x01: _remap_tile(tile_b, remap_ab),
                    0x02: _hflip_tile(_remap_tile(tile_c, remap_c)),
                    0x03: solid_tile,
                    0x04: novel_tile,
                    0x05: novel_tile,  # pre-marked custom_approved
                }
            )
            sheet_path = gfx / "test_sheet.txt"
            sheet_path.write_text(sheet_codec.grid_to_text(sheet_grid), encoding="utf-8")
            decoded_sha = hashlib.sha256(sheet_codec.grid_to_sheet(sheet_grid)).hexdigest()

            initial = _make_manifest(
                [
                    {
                        "id": "oosg:0xE3:w0",
                        "sheet_kind": "oosg_global",
                        "global_sheet": "0xE3",
                        "sprite_sheet": None,
                        "worlds": [0],
                        "flag": None,
                        "source_manifest": "Data/graphics/source_sprite_sheets.json",
                        "source_file": "Data/graphics/test_sheet.txt",
                        "source_sha256": decoded_sha,
                        "bpp": 3,
                        "tile_count": 64,
                        "ranges": [
                            {"start": "0x00", "end": "0x04", "class": "unknown"},
                            {
                                "start": "0x05",
                                "end": "0x05",
                                "class": "custom_approved",
                                "approval": {"ref": "scawful 2026-12-07 preserved test"},
                            },
                            {"start": "0x06", "end": "0x3F", "class": "unknown"},
                        ],
                    }
                ]
            )

            populated, stats = gp.populate_provenance(
                initial, root, donor_pngs=[donor_path]
            )
            self.assertEqual(stats["sheets_scanned"], 1)
            self.assertEqual(stats["donor_solid_tiles_skipped"], 1)
            self.assertEqual(stats["donor_low_info_tiles_skipped"], 0)
            self.assertEqual(
                gp.validate_manifest(populated, repo_root=root, check_donor_hashes=True),
                [],
            )

            ranges = populated["sheets"][0]["ranges"]
            # 0x00..0x01 coalesced horizontally into [0, 0, 16, 8]
            self.assertEqual(ranges[0]["start"], "0x00")
            self.assertEqual(ranges[0]["end"], "0x01")
            self.assertEqual(ranges[0]["class"], "donor")
            self.assertEqual(ranges[0]["donor"]["file"], "Data/graphics/synthetic_donor.png")
            self.assertEqual(ranges[0]["donor"]["sha256"], donor_sha)
            self.assertEqual(ranges[0]["donor"]["rect"], [0, 0, 16, 8])
            self.assertEqual(ranges[0]["donor"]["palette_map"], {"0": 0, "5": 1, "6": 2, "7": 3})
            self.assertFalse(ranges[0]["donor"]["hflip"])
            self.assertFalse(ranges[0]["donor"]["vflip"])
            self.assertEqual(ranges[0]["donor"]["match_strength"], "high")

            # 0x02 H-flipped match at [16, 0, 8, 8]
            self.assertEqual(ranges[1]["start"], "0x02")
            self.assertEqual(ranges[1]["end"], "0x02")
            self.assertEqual(ranges[1]["class"], "donor")
            self.assertEqual(ranges[1]["donor"]["rect"], [16, 0, 8, 8])
            self.assertEqual(ranges[1]["donor"]["palette_map"], {"0": 0, "4": 1, "5": 2, "6": 3})
            self.assertTrue(ranges[1]["donor"]["hflip"])
            self.assertFalse(ranges[1]["donor"]["vflip"])
            self.assertEqual(ranges[1]["donor"]["match_strength"], "high")

            # 0x03 solid tile -> unknown (never false-matched)
            self.assertEqual(ranges[2]["start"], "0x03")
            self.assertEqual(ranges[2]["end"], "0x03")
            self.assertEqual(ranges[2]["class"], "unknown")

            # 0x04 novel tile -> unknown (never guessed)
            self.assertEqual(ranges[3]["start"], "0x04")
            self.assertEqual(ranges[3]["end"], "0x04")
            self.assertEqual(ranges[3]["class"], "unknown")

            # 0x05 custom_approved preserved
            self.assertEqual(ranges[4]["start"], "0x05")
            self.assertEqual(ranges[4]["end"], "0x05")
            self.assertEqual(ranges[4]["class"], "custom_approved")

            # 0x06..0x3F blank -> unknown with blank=True
            self.assertEqual(ranges[5]["start"], "0x06")
            self.assertEqual(ranges[5]["end"], "0x3F")
            self.assertEqual(ranges[5]["class"], "unknown")
            self.assertTrue(ranges[5]["blank"])

    def test_donor_minimum_information_floor_rejects_weak_matches(self) -> None:
        # Failing case 1: exact spr:0x40 tile 0x0E pattern (63 zeros + 1 corner pixel)
        one_px_donor = [[0] * 8 for _ in range(8)]
        one_px_donor[0][0] = 2
        one_px_target = [[0] * 8 for _ in range(8)]
        one_px_target[7][7] = 5

        # Failing case 2: 2-color dense tile (32 nonzero pixels, but only 2 distinct values)
        two_color_dense = [[1] * 8 if y < 4 else [0] * 8 for y in range(8)]

        # Failing case 3: 3-color sparse speck (3 distinct values, only 4 nonzero pixels < 8)
        three_color_sparse = [[1, 1, 2, 2, 0, 0, 0, 0]] + [[0] * 8 for _ in range(7)]

        # Control 1: 3-color tile with 10 nonzero pixels -> passes floor as match_strength="medium"
        three_color_medium = [
            [1, 1, 1, 1, 1, 0, 0, 0],
            [2, 2, 2, 2, 2, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
        ]

        # Control 2: 4-color tile with 12 nonzero pixels -> passes floor as match_strength="high"
        four_color_high = [
            [1, 1, 1, 1, 0, 0, 0, 0],
            [2, 2, 2, 2, 0, 0, 0, 0],
            [3, 3, 3, 3, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
        ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gfx = root / "Data/graphics"
            gfx.mkdir(parents=True)

            donor_px = [0] * (128 * 32)
            for tx_idx, tile8 in (
                (0, one_px_donor),
                (1, two_color_dense),
                (2, three_color_sparse),
                (3, three_color_medium),
                (4, four_color_high),
            ):
                for y in range(8):
                    for x in range(8):
                        donor_px[y * 128 + (tx_idx * 8 + x)] = tile8[y][x]
            donor_im = Image.new("P", (128, 32))
            donor_im.putpalette([i for i in range(256) for _ in range(3)])
            donor_im.putdata(donor_px)
            donor_path = gfx / "floor_donor.png"
            donor_im.save(donor_path)

            sheet_grid = _make_grid_with_tiles(
                {
                    0x00: one_px_target,
                    0x01: _remap_tile(two_color_dense, {0: 0, 1: 5}),
                    0x02: _remap_tile(three_color_sparse, {0: 0, 1: 4, 2: 5}),
                    0x03: _remap_tile(three_color_medium, {0: 0, 1: 4, 2: 5}),
                    0x04: _remap_tile(four_color_high, {0: 0, 1: 4, 2: 5, 3: 6}),
                }
            )
            sheet_path = gfx / "floor_sheet.txt"
            sheet_path.write_text(sheet_codec.grid_to_text(sheet_grid), encoding="utf-8")
            decoded_sha = hashlib.sha256(sheet_codec.grid_to_sheet(sheet_grid)).hexdigest()

            initial = _make_manifest(
                [
                    {
                        "id": "spr:0x40",
                        "sheet_kind": "sprite_override",
                        "global_sheet": "0xB3",
                        "sprite_sheet": "0x40",
                        "worlds": None,
                        "flag": None,
                        "source_manifest": "Data/graphics/source_sprite_sheets.json",
                        "source_file": "Data/graphics/floor_sheet.txt",
                        "source_sha256": decoded_sha,
                        "bpp": 3,
                        "tile_count": 64,
                        "ranges": [{"start": "0x00", "end": "0x3F", "class": "unknown"}],
                    }
                ]
            )

            populated, stats = gp.populate_provenance(
                initial, root, donor_pngs=[donor_path]
            )
            self.assertEqual(stats["donor_low_info_tiles_skipped"], 3)
            self.assertEqual(stats["target_low_info_tiles_skipped"], 3)
            self.assertEqual(stats["donor_tiles_indexed"], 2)
            self.assertEqual(
                gp.validate_manifest(populated, repo_root=root, check_donor_hashes=True),
                [],
            )

            ranges = populated["sheets"][0]["ranges"]
            # 0x00..0x02 rejected by minimum-information floor -> coalesced unknown
            self.assertEqual(ranges[0]["start"], "0x00")
            self.assertEqual(ranges[0]["end"], "0x02")
            self.assertEqual(ranges[0]["class"], "unknown")
            self.assertIn("Low-information Tile8", ranges[0]["note"])

            # 0x03 control 1 (3 colors, 10 nonzero px) -> medium donor match
            self.assertEqual(ranges[1]["start"], "0x03")
            self.assertEqual(ranges[1]["end"], "0x03")
            self.assertEqual(ranges[1]["class"], "donor")
            self.assertEqual(ranges[1]["donor"]["rect"], [24, 0, 8, 8])
            self.assertEqual(ranges[1]["donor"]["palette_map"], {"0": 0, "4": 1, "5": 2})
            self.assertEqual(ranges[1]["donor"]["match_strength"], "medium")

            # 0x04 control 2 (4 colors, 12 nonzero px) -> high donor match
            self.assertEqual(ranges[2]["start"], "0x04")
            self.assertEqual(ranges[2]["end"], "0x04")
            self.assertEqual(ranges[2]["class"], "donor")
            self.assertEqual(ranges[2]["donor"]["rect"], [32, 0, 8, 8])
            self.assertEqual(ranges[2]["donor"]["palette_map"], {"0": 0, "4": 1, "5": 2, "6": 3})
            self.assertEqual(ranges[2]["donor"]["match_strength"], "high")

            # 0x05..0x3F blank -> unknown with blank=True
            self.assertEqual(ranges[3]["start"], "0x05")
            self.assertEqual(ranges[3]["end"], "0x3F")
            self.assertEqual(ranges[3]["class"], "unknown")
            self.assertTrue(ranges[3]["blank"])

        # Schema validation rejects 2-entry palette_map and invalid match_strength
        bad_weak = _make_manifest(
            [
                {
                    "id": "bad:weak_donor",
                    "bpp": 3,
                    "tile_count": 64,
                    "ranges": [
                        {
                            "start": "0x00",
                            "end": "0x3F",
                            "class": "donor",
                            "donor": {
                                "file": "Data/graphics/donor.png",
                                "sha256": _sha("2"),
                                "rect": [0, 0, 8, 8],
                                "palette_map": {"0": 0, "5": 2},
                                "match_strength": "weak",
                            },
                        }
                    ],
                }
            ]
        )
        weak_errors = "\n".join(gp.validate_manifest(bad_weak))
        self.assertIn("minimum 3 required", weak_errors)
        self.assertIn("donor.match_strength", weak_errors)

    def test_portable_donor_paths_format_and_check_donor_hashes(self) -> None:
        tile_a = [
            [1, 1, 1, 1, 1, 1, 1, 1],
            [1, 2, 2, 2, 2, 0, 0, 0],
            [1, 2, 3, 3, 0, 0, 0, 0],
            [1, 2, 3, 0, 0, 0, 0, 0],
            [1, 0, 0, 0, 0, 0, 0, 0],
            [1, 0, 0, 0, 0, 0, 0, 0],
            [1, 0, 0, 0, 0, 0, 0, 0],
            [1, 0, 0, 0, 0, 0, 0, 0],
        ]

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_home = base / "home_alice"
            repo_root = fake_home / "src/hobby/oracle-of-secrets"
            reflib = fake_home / "Zelda/ReferenceLibrary"
            third_party = fake_home / "src/third_party"
            oracles_disasm = third_party / "oracles-disasm"
            afs_project = fake_home / ".context/projects/oracle-of-secrets"

            disasm_png = oracles_disasm / "gfx_compressible/seasons/gfx_tileset_onox_castle.png"
            other_tp_png = third_party / "other_pack/tiles.png"
            home_png = fake_home / "Documents/Zelda/Graphics/custom_donor.png"
            repo_png = repo_root / "Data/graphics/in_repo_donor.png"
            reflib_png = reflib / "sources/mc_donor.png"
            afs_png = afs_project / "scratchpad/donor.png"
            for p in (disasm_png, other_tp_png, home_png, repo_png, reflib_png, afs_png):
                p.parent.mkdir(parents=True, exist_ok=True)

            donor_px = [0] * (128 * 32)
            for y in range(8):
                for x in range(8):
                    donor_px[y * 128 + x] = tile_a[y][x]
            donor_im = Image.new("P", (128, 32))
            donor_im.putpalette([i for i in range(256) for _ in range(3)])
            donor_im.putdata(donor_px)
            for p in (disasm_png, other_tp_png, home_png, repo_png, reflib_png, afs_png):
                donor_im.save(p)
            disasm_sha = hashlib.sha256(disasm_png.read_bytes()).hexdigest()

            root_kwargs = {
                "reflib": reflib,
                "oracles_disasm": oracles_disasm,
                "third_party": third_party,
                "afs_project": afs_project,
                "home": fake_home,
            }

            # Example: external oracles-disasm / third_party / AFS / home paths are portable
            self.assertEqual(
                gp.portable_donor_path(disasm_png, repo_root, **root_kwargs),
                "$ORACLES_DISASM/gfx_compressible/seasons/gfx_tileset_onox_castle.png",
            )
            self.assertEqual(
                gp.portable_donor_path(other_tp_png, repo_root, **root_kwargs),
                "$OOS_THIRD_PARTY/other_pack/tiles.png",
            )
            self.assertEqual(
                gp.portable_donor_path(afs_png, repo_root, **root_kwargs),
                "$OOS_AFS_PROJECT/scratchpad/donor.png",
            )
            self.assertEqual(
                gp.portable_donor_path(home_png, repo_root, **root_kwargs),
                "~/Documents/Zelda/Graphics/custom_donor.png",
            )

            # Control: repo-relative and $OOS_REFERENCE_LIBRARY paths remain unchanged
            self.assertEqual(
                gp.portable_donor_path(repo_png, repo_root, **root_kwargs),
                "Data/graphics/in_repo_donor.png",
            )
            self.assertEqual(
                gp.portable_donor_path(reflib_png, repo_root, **root_kwargs),
                "$OOS_REFERENCE_LIBRARY/sources/mc_donor.png",
            )

            # Both $VAR/ and ${VAR}/ forms resolve to the real file
            self.assertEqual(
                gp.resolve_donor_path(
                    "$ORACLES_DISASM/gfx_compressible/seasons/gfx_tileset_onox_castle.png",
                    repo_root,
                    **root_kwargs,
                ).resolve(),
                disasm_png.resolve(),
            )
            self.assertEqual(
                gp.resolve_donor_path(
                    "${ORACLES_DISASM}/gfx_compressible/seasons/gfx_tileset_onox_castle.png",
                    repo_root,
                    **root_kwargs,
                ).resolve(),
                disasm_png.resolve(),
            )
            self.assertEqual(
                gp.resolve_donor_path(
                    "~/Documents/Zelda/Graphics/custom_donor.png",
                    repo_root,
                    **root_kwargs,
                ).resolve(),
                home_png.resolve(),
            )

            # End-to-end --populate emits $ORACLES_DISASM/... and --check-donor-hashes
            # resolves it on a simulated second checkout via ORACLES_DISASM env var.
            sheet_grid = _make_grid_with_tiles(
                {0x00: _remap_tile(tile_a, {0: 0, 1: 5, 2: 6, 3: 7})}
            )
            sheet_path = repo_root / "Data/graphics/test_disasm_sheet.txt"
            sheet_path.write_text(sheet_codec.grid_to_text(sheet_grid), encoding="utf-8")
            decoded_sha = hashlib.sha256(sheet_codec.grid_to_sheet(sheet_grid)).hexdigest()

            initial = _make_manifest(
                [
                    {
                        "id": "oosg:0xE9:w3",
                        "sheet_kind": "oosg_global",
                        "global_sheet": "0xE9",
                        "sprite_sheet": None,
                        "worlds": [3],
                        "flag": None,
                        "source_manifest": "Data/graphics/source_sprite_sheets.json",
                        "source_file": "Data/graphics/test_disasm_sheet.txt",
                        "source_sha256": decoded_sha,
                        "bpp": 3,
                        "tile_count": 64,
                        "ranges": [{"start": "0x00", "end": "0x3F", "class": "unknown"}],
                    }
                ]
            )

            populated, _ = gp.populate_provenance(
                initial,
                repo_root,
                donor_pngs=[disasm_png],
                **root_kwargs,
            )
            donor_entry = populated["sheets"][0]["ranges"][0]["donor"]
            self.assertEqual(
                donor_entry["file"],
                "$ORACLES_DISASM/gfx_compressible/seasons/gfx_tileset_onox_castle.png",
            )
            self.assertEqual(donor_entry["sha256"], disasm_sha)

            manifest_path = base / "populated_provenance.json"
            manifest_path.write_text(json.dumps(populated), encoding="utf-8")

            # Simulated second checkout at a different location resolves via ORACLES_DISASM
            second_disasm = base / "bob_checkout/oracles-disasm"
            second_png = second_disasm / "gfx_compressible/seasons/gfx_tileset_onox_castle.png"
            second_png.parent.mkdir(parents=True, exist_ok=True)
            second_png.write_bytes(disasm_png.read_bytes())

            with mock.patch.dict(os.environ, {"ORACLES_DISASM": str(second_disasm)}):
                rc_ok = gp.main(
                    [
                        "--root",
                        str(repo_root),
                        "--manifest",
                        str(manifest_path),
                        "--no-check-sync",
                        "--check-donor-hashes",
                    ]
                )
                self.assertEqual(rc_ok, 0)

            # Missing donor under empty ORACLES_DISASM -> FAIL (rc=1)
            empty_disasm = base / "empty_disasm"
            empty_disasm.mkdir()
            with mock.patch.dict(os.environ, {"ORACLES_DISASM": str(empty_disasm)}):
                rc_missing = gp.main(
                    [
                        "--root",
                        str(repo_root),
                        "--manifest",
                        str(manifest_path),
                        "--no-check-sync",
                        "--check-donor-hashes",
                    ]
                )
                self.assertEqual(rc_missing, 1)

            # Modified donor bytes -> SHA mismatch FAIL (rc=1)
            second_png.write_bytes(disasm_png.read_bytes() + b"\x00")
            with mock.patch.dict(os.environ, {"ORACLES_DISASM": str(second_disasm)}):
                rc_mismatch = gp.main(
                    [
                        "--root",
                        str(repo_root),
                        "--manifest",
                        str(manifest_path),
                        "--no-check-sync",
                        "--check-donor-hashes",
                    ]
                )
                self.assertEqual(rc_mismatch, 1)

    def test_cross_sheet_exact_vanilla_rule_and_schema(self) -> None:
        # Exact 2-color diagonal bevel (indices 5 & 7, 64 nonzero px), modeled on oosg:0xEA:w2 tile 0x1F.
        two_color_bevel = [
            [5, 5, 7, 7, 7, 7, 7, 7],
            [5, 5, 5, 5, 7, 7, 7, 7],
            [5, 5, 5, 5, 5, 5, 7, 7],
            [5, 5, 5, 5, 5, 5, 5, 5],
            [5, 5, 5, 5, 5, 5, 5, 5],
            [5, 5, 5, 5, 5, 5, 5, 5],
            [5, 5, 5, 5, 5, 5, 5, 5],
            [5, 5, 5, 5, 5, 5, 5, 5],
        ]
        # 2-color sparse tile (only 4 nonzero pixels < 8 floor)
        two_color_sparse = [[5, 5, 5, 5, 0, 0, 0, 0]] + [[0] * 8 for _ in range(7)]
        # 3-color asymmetric tile (12 nonzero pixels >= 8, 3 distinct values >= 3)
        three_color_tile = [
            [1, 1, 1, 1, 1, 1, 0, 0],
            [2, 2, 2, 2, 0, 0, 0, 0],
            [2, 2, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
        ]
        solid_tile = [[5] * 8 for _ in range(8)]

        def _flat(tile8: list[list[int]]) -> tuple[int, ...]:
            return tuple(v for row in tile8 for v in row)

        self.assertTrue(gp.tile8_has_min_vanilla_exact_info(_flat(two_color_bevel)))
        self.assertFalse(gp.tile8_has_min_donor_info(_flat(two_color_bevel)))
        self.assertFalse(gp.tile8_has_min_vanilla_exact_info(_flat(two_color_sparse)))
        self.assertFalse(gp.tile8_has_min_vanilla_exact_info(_flat(solid_tile)))
        self.assertTrue(gp.tile8_has_min_donor_info(_flat(three_color_tile)))

        blank_flat = (0,) * 64
        vanilla_sheet_59 = [blank_flat] * 64
        vanilla_sheet_59[0x08] = _flat(two_color_bevel)
        vanilla_sheet_59[0x09] = _flat(two_color_sparse)
        vanilla_sheet_59[0x0A] = _flat(three_color_tile)
        vanilla_sheet_59[0x0B] = _flat(solid_tile)
        vanilla_sha = _sha("9")
        vanilla_idx = gp.build_vanilla_index({0x59: vanilla_sheet_59}, vanilla_sha)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gfx = root / "Data/graphics"
            gfx.mkdir(parents=True)

            sheet_grid = _make_grid_with_tiles(
                {
                    # Example: 2-color exact match (>=8 nonzero px, no flip, same indices) -> vanilla exact
                    0x00: two_color_bevel,
                    # Control 1: same 2-color tile palette-remapped -> NOT exact, below 3-color floor -> unknown
                    0x01: _remap_tile(two_color_bevel, {5: 4, 7: 6}),
                    # Control 2: same 2-color tile H-flipped -> NOT exact, below 3-color floor -> unknown
                    0x02: _hflip_tile(two_color_bevel),
                    # Control 3: 2-color sparse exact match (4 nonzero px < 8) -> unknown
                    0x03: two_color_sparse,
                    # Control 4: solid single-color tile -> unknown (excluded from cross-sheet match)
                    0x04: solid_tile,
                    # Control 5: 3-color H-flipped & remapped tile -> vanilla canonical_bijection
                    0x05: _hflip_tile(_remap_tile(three_color_tile, {0: 0, 1: 4, 2: 5})),
                }
            )
            sheet_path = gfx / "vanilla_rule_sheet.txt"
            sheet_path.write_text(sheet_codec.grid_to_text(sheet_grid), encoding="utf-8")
            decoded_sha = hashlib.sha256(sheet_codec.grid_to_sheet(sheet_grid)).hexdigest()

            initial = _make_manifest(
                [
                    {
                        "id": "oosg:0xEA:w2:ENABLE_SKY_OVERWORLD_GRAPHICS",
                        "sheet_kind": "oosg_global",
                        "global_sheet": "0xEA",
                        "sprite_sheet": None,
                        "worlds": [2],
                        "flag": "ENABLE_SKY_OVERWORLD_GRAPHICS",
                        "source_manifest": "Data/graphics/source_sprite_sheets.json",
                        "source_file": "Data/graphics/vanilla_rule_sheet.txt",
                        "source_sha256": decoded_sha,
                        "bpp": 3,
                        "tile_count": 64,
                        "ranges": [{"start": "0x00", "end": "0x3F", "class": "unknown"}],
                    }
                ]
            )

            populated, stats = gp.populate_provenance(
                initial, root, vanilla_index=vanilla_idx
            )
            self.assertTrue(stats["vanilla_rom_indexed"])
            self.assertEqual(stats["min_vanilla_exact_colors"], 2)
            self.assertEqual(stats["target_low_info_tiles_skipped"], 3)
            self.assertEqual(gp.validate_manifest(populated), [])

            rules = populated["matching_rules"]
            self.assertEqual(rules, gp.build_matching_rules())
            self.assertEqual(rules["vanilla_cross_sheet_exact"]["min_distinct_colors"], 2)
            self.assertEqual(rules["vanilla_cross_sheet_exact"]["min_nonzero_pixels"], 8)
            self.assertFalse(rules["vanilla_cross_sheet_exact"]["allows_flips"])
            self.assertFalse(rules["vanilla_cross_sheet_exact"]["allows_palette_bijection"])
            self.assertTrue(rules["vanilla_cross_sheet_exact"]["excludes_blank_and_solid"])
            self.assertEqual(rules["donor_canonical"]["min_distinct_colors"], 3)

            ranges = populated["sheets"][0]["ranges"]
            self.assertEqual(ranges[0]["start"], "0x00")
            self.assertEqual(ranges[0]["end"], "0x00")
            self.assertEqual(ranges[0]["class"], "vanilla")
            self.assertEqual(ranges[0]["vanilla"]["sheet"], "0x59")
            self.assertEqual(ranges[0]["vanilla"]["match_method"], "exact")
            self.assertEqual(ranges[0]["vanilla"]["source_tiles"], ["0x08"])
            self.assertEqual(ranges[0]["vanilla"]["vanilla_rom_sha256"], vanilla_sha)

            self.assertEqual(ranges[1]["start"], "0x01")
            self.assertEqual(ranges[1]["end"], "0x03")
            self.assertEqual(ranges[1]["class"], "unknown")
            self.assertIn("Low-information Tile8", ranges[1]["note"])

            self.assertEqual(ranges[2]["start"], "0x04")
            self.assertEqual(ranges[2]["end"], "0x04")
            self.assertEqual(ranges[2]["class"], "unknown")
            self.assertIn("Solid single-color Tile8", ranges[2]["note"])

            self.assertEqual(ranges[3]["start"], "0x05")
            self.assertEqual(ranges[3]["end"], "0x05")
            self.assertEqual(ranges[3]["class"], "vanilla")
            self.assertEqual(ranges[3]["vanilla"]["sheet"], "0x59")
            self.assertEqual(ranges[3]["vanilla"]["match_method"], "canonical_bijection")
            self.assertEqual(ranges[3]["vanilla"]["source_tiles"], ["0x0A"])

            self.assertEqual(ranges[4]["start"], "0x06")
            self.assertEqual(ranges[4]["end"], "0x3F")
            self.assertEqual(ranges[4]["class"], "unknown")
            self.assertTrue(ranges[4]["blank"])

        # Schema validator rejects invalid matching_rules contracts
        bad_rules_manifest = _make_manifest(
            [
                {
                    "id": "oosg:0xEA:w2",
                    "bpp": 3,
                    "tile_count": 64,
                    "ranges": [{"start": "0x00", "end": "0x3F", "class": "unknown"}],
                }
            ]
        )
        bad_rules = gp.build_matching_rules()
        bad_rules["vanilla_cross_sheet_exact"]["allows_flips"] = True
        bad_rules["vanilla_cross_sheet_exact"]["min_distinct_colors"] = 1
        bad_rules["donor_canonical"]["min_distinct_colors"] = 2
        bad_rules_manifest["matching_rules"] = bad_rules
        rule_errors = "\n".join(gp.validate_manifest(bad_rules_manifest))
        self.assertIn("vanilla_cross_sheet_exact.allows_flips", rule_errors)
        self.assertIn("vanilla_cross_sheet_exact.min_distinct_colors", rule_errors)
        self.assertIn("donor_canonical.min_distinct_colors", rule_errors)

    def test_cli_end_to_end_write_baseline_and_ratchet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = root / "provenance.json"
            baseline_path = root / "baseline.json"
            out_json = root / "report.json"
            out_md = root / "report.md"

            manifest = _make_manifest(
                [
                    {
                        "id": "spr:0x0F",
                        "bpp": 3,
                        "tile_count": 64,
                        "ranges": [
                            {
                                "start": "0x00",
                                "end": "0x03",
                                "class": "custom_approved",
                                "approval": {"ref": "scawful test"},
                            },
                            {"start": "0x04", "end": "0x3F", "class": "unknown"},
                        ],
                    }
                ]
            )
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            rc_write = gp.main(
                [
                    "--root",
                    str(root),
                    "--manifest",
                    str(manifest_path),
                    "--no-check-sync",
                    "--write-baseline",
                    str(baseline_path),
                    "--out-json",
                    str(out_json),
                    "--out-md",
                    str(out_md),
                ]
            )
            self.assertEqual(rc_write, 0)
            self.assertTrue(baseline_path.is_file())
            self.assertTrue(out_json.is_file())
            self.assertTrue(out_md.is_file())

            # Re-run against baseline -> PASS (0)
            rc_pass = gp.main(
                [
                    "--root",
                    str(root),
                    "--manifest",
                    str(manifest_path),
                    "--no-check-sync",
                    "--baseline",
                    str(baseline_path),
                ]
            )
            self.assertEqual(rc_pass, 0)

            # Regress unknown count (60 -> 64) -> FAIL (1)
            manifest["sheets"][0]["ranges"] = [{"start": "0x00", "end": "0x3F", "class": "unknown"}]
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            rc_fail = gp.main(
                [
                    "--root",
                    str(root),
                    "--manifest",
                    str(manifest_path),
                    "--no-check-sync",
                    "--baseline",
                    str(baseline_path),
                ]
            )
            self.assertEqual(rc_fail, 1)

            # Missing manifest -> exit 2
            rc_missing = gp.main(["--manifest", str(root / "does_not_exist.json")])
            self.assertEqual(rc_missing, 2)

            # Invalid floor argument -> exit 2
            rc_bad_floor = gp.main(["--manifest", str(manifest_path), "--min-donor-colors", "1"])
            self.assertEqual(rc_bad_floor, 2)

    def test_repo_provenance_manifest_valid_and_in_sync(self) -> None:
        manifest_path = REPO_ROOT / "Data/graphics/provenance.json"
        self.assertTrue(manifest_path.is_file(), f"Missing {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(gp.validate_manifest(manifest, repo_root=REPO_ROOT), [])
        self.assertEqual(gp.check_manifest_sync(manifest, REPO_ROOT), [])
        counts = gp.compute_counts(manifest)
        self.assertEqual(counts["totals"]["sheet_count"], 93)
        self.assertEqual(counts["totals"]["total_tiles"], 93 * 64)

    def test_repo_baseline_matches_provenance_manifest(self) -> None:
        manifest_path = REPO_ROOT / "Data/graphics/provenance.json"
        baseline_path = REPO_ROOT / "Tests/baselines/gfx_provenance/baseline.json"
        self.assertTrue(baseline_path.is_file(), f"Missing {baseline_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        self.assertEqual(baseline.get("schema"), gp.BASELINE_SCHEMA_ID)
        self.assertEqual(len(baseline.get("per_sheet_unknown", {})), 93)
        self.assertEqual(len(baseline.get("per_sheet_unknown_nonblank", {})), 93)
        counts = gp.compute_counts(manifest)
        r_all = gp.evaluate_ratchet(counts, baseline, exclude_blank=False)
        self.assertTrue(r_all["ok"], f"All-unknown ratchet failed: {r_all['violations']}")
        r_nonblank = gp.evaluate_ratchet(counts, baseline, exclude_blank=True)
        self.assertTrue(r_nonblank["ok"], f"Nonblank ratchet failed: {r_nonblank['violations']}")

    def test_resolve_donor_path_env_default_control_and_legacy_warning(self) -> None:
        import portable_donor_paths as pdp  # noqa: E402

        self.assertIs(gp.resolve_donor_path, pdp.resolve_donor_path)
        self.assertIs(gp.portable_donor_path, pdp.portable_donor_path)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo_root = base / "repo"
            fake_home = base / "home"
            default_disasm = fake_home / "src/third_party/oracles-disasm"
            override_disasm = base / "env-oracles-disasm"
            rel = "gfx_compressible/seasons/gfx_tileset_onox_castle.png"
            for p in (default_disasm / rel, override_disasm / rel, repo_root / "Data/graphics/ctrl.png"):
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"png")
            legacy_abs = base / "legacy_abs.png"
            legacy_abs.write_bytes(b"png")

            clean_env = {
                k: v
                for k, v in os.environ.items()
                if k not in ("ORACLES_DISASM", "OOS_ORACLES_DISASM", "OOS_THIRD_PARTY")
            }
            clean_env["HOME"] = str(fake_home)

            with mock.patch.dict(os.environ, {**clean_env, "ORACLES_DISASM": str(override_disasm)}, clear=True):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    self.assertEqual(
                        gp.resolve_donor_path(f"$ORACLES_DISASM/{rel}", repo_root).resolve(),
                        (override_disasm / rel).resolve(),
                    )
                self.assertEqual(caught, [])

            with mock.patch.dict(os.environ, clean_env, clear=True):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    self.assertEqual(
                        gp.resolve_donor_path(f"$ORACLES_DISASM/{rel}", repo_root).resolve(),
                        (default_disasm / rel).resolve(),
                    )
                    self.assertEqual(
                        gp.portable_donor_path("Data/graphics/ctrl.png", repo_root),
                        "Data/graphics/ctrl.png",
                    )
                self.assertEqual(caught, [])

            with warnings.catch_warnings(record=True) as caught_legacy:
                warnings.simplefilter("always")
                resolved = gp.resolve_donor_path(str(legacy_abs), repo_root)
            self.assertEqual(resolved.resolve(), legacy_abs.resolve())
            self.assertTrue(any(issubclass(w.category, gp.LegacyAbsolutePathWarning) for w in caught_legacy))

    def test_collect_donor_pngs_skips_repo_editable_and_npc_catalog_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo_root = base / "repo"
            cat_dir = repo_root / "Data/graphics/mcgfx_catalog"
            cat_dir.mkdir(parents=True)
            fake_home = base / "home"
            reflib = fake_home / "Zelda/ReferenceLibrary"

            editable_png = repo_root / "Data/graphics/editable/hos_timber_a/hos_timber_a_editable.png"
            npc_png = repo_root / "Data/graphics/npcs/eon_jabu_maw.png"
            local_png = repo_root / "Data/graphics/local_donor.png"
            ext_png = reflib / "sources/documents-zelda/Graphics/MCGFX/DeepwoodShrine1.png"
            for p in (editable_png, npc_png, local_png, ext_png):
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"png")

            cat_doc = {
                "schema_version": 1,
                "sheet_inventory": {
                    "items": [
                        {
                            "id": "hos_timber_a_editable",
                            "path": "Data/graphics/editable/hos_timber_a/hos_timber_a_editable.png",
                        },
                        {"id": "eon_jabu_maw", "path": "Data/graphics/npcs/eon_jabu_maw.png"},
                        {"id": "local_donor", "path": "Data/graphics/local_donor.png"},
                        {
                            "id": "ext_donor",
                            "path": "$OOS_REFERENCE_LIBRARY/sources/documents-zelda/Graphics/MCGFX/DeepwoodShrine1.png",
                        },
                    ]
                },
                "objects": [],
            }
            (cat_dir / "sample_catalog.json").write_text(json.dumps(cat_doc), encoding="utf-8")

            existing, missing = gp.collect_donor_pngs(
                repo_root,
                use_mcgfx_catalog=True,
                reflib=reflib,
                home=fake_home,
            )
            self.assertEqual(missing, [])
            self.assertEqual({p.resolve() for p in existing}, {local_png.resolve(), ext_png.resolve()})

            # Control: explicit extra_pngs are still honored even under editable/
            existing_explicit, _ = gp.collect_donor_pngs(
                repo_root,
                extra_pngs=[editable_png],
                use_mcgfx_catalog=True,
                reflib=reflib,
                home=fake_home,
            )
            self.assertIn(editable_png.resolve(), {p.resolve() for p in existing_explicit})


if __name__ == "__main__":
    unittest.main()
