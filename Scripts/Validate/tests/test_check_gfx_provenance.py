"""Unit tests for Scripts/Validate/check_gfx_provenance.py (synthetic fixtures, no ROM needed)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
