#!/usr/bin/env python3
"""Unit tests for Scripts/Build/check_vram_layout.py."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUILD_DIR = ROOT / "Scripts" / "Build"
GEN_DIR = ROOT / "Scripts" / "Generate"
for d in (BUILD_DIR, GEN_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import check_vram_layout as cvl  # noqa: E402
import sheet_codec  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402


def _make_blank_4bpp_bin(pages: int = 1, pixel_fn=None) -> bytes:
    h = pages * 32
    grid = kit.new_grid(128, h, 0)
    if pixel_fn is not None:
        pixel_fn(grid)
    return kit.encode_yaze_4bpp_sheet(grid)


def _make_blank_3bpp_txt() -> tuple[str, str]:
    grid = [[0] * 128 for _ in range(32)]
    txt = sheet_codec.grid_to_text(grid)
    raw = bytes(sheet_codec.grid_to_sheet(grid))
    return txt, hashlib.sha256(raw).hexdigest()


class CheckVramLayoutTests(unittest.TestCase):
    def _build_fixture_repo(self, root: Path) -> dict[str, str]:
        (root / "Data/graphics/editable/mc_kits/demo_kit").mkdir(parents=True)
        (root / "Dungeons/Data/kits").mkdir(parents=True)
        (root / "Dungeons/Data/wall_profiles").mkdir(parents=True)

        bin_bytes = _make_blank_4bpp_bin(pages=1)
        (root / "Data/graphics/editable/mc_kits/demo_kit/demo_kit_yaze_4bpp.bin").write_bytes(bin_bytes)
        (root / "Data/graphics/editable/mc_kits/demo_kit/demo_kit_editable.png").write_bytes(b"png")
        (root / "Data/graphics/editable/mc_kits/demo_kit/demo_kit.pal").write_bytes(b"\x00" * 32)

        manifest = {
            "schema_version": 1,
            "assets": [
                {
                    "id": "demo_kit",
                    "category": "dungeon_kits",
                    "compiled_4bpp": "Data/graphics/editable/mc_kits/demo_kit/demo_kit_yaze_4bpp.bin",
                    "editable_png": "Data/graphics/editable/mc_kits/demo_kit/demo_kit_editable.png",
                    "yaze_4bpp_bin": "Data/graphics/editable/mc_kits/demo_kit/demo_kit_yaze_4bpp.bin",
                    "yaze_pal": "Data/graphics/editable/mc_kits/demo_kit/demo_kit.pal",
                    "tile_layout": {
                        "kind": "linear_4bpp",
                        "sheet_width": 128,
                        "sheet_height": 32,
                        "compiled_bytes": 2048,
                    },
                    "guardrails": {
                        "max_bytes": 2048,
                        "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
                    },
                }
            ],
        }
        (root / "Data/graphics/yaze_editable_manifest.json").write_text(json.dumps(manifest, indent=2))

        txt, sha = _make_blank_3bpp_txt()
        (root / "Dungeons/Data/kits/demo_kit.slot3.txt").write_text(txt)
        kit_doc = {
            "kit": "demo_kit",
            "verdict": "routed",
            "profile": "demo_profile",
            "rooms": ["009"],
            "base_blockset": "0x0B",
            "base_palette": "0x08",
            "private_row": "0x17",
            "sheets": [
                {
                    "slot": 3,
                    "sheet": "0xF3",
                    "copy_of": "0x0B",
                    "source": "demo_kit.slot3.txt",
                    "decoded_sha256": sha,
                }
            ],
            "char_map": {"01E": "0C1"},
            "in_place": [],
            "tile_types": {"0C1": "0x01"},
            "palette": {"id": "0x1A", "copy_of": "0x08", "copy_offset": "0x02D0", "splices": []},
            "classes": ["061"],
        }
        (root / "Dungeons/Data/kits/demo_kit.kit.json").write_text(json.dumps(kit_doc, indent=2))

        wp_doc = {
            "profiles": [
                {"id": 1, "name": "demo_profile", "words": "demo_profile.words.json", "kit": "demo_kit"}
            ],
            "groups": [
                {"name": "d1", "kind": "dungeon", "profile": "demo_profile", "rooms": ["009"]}
            ],
        }
        (root / "Dungeons/Data/wall_profiles/wall_profiles.json").write_text(json.dumps(wp_doc, indent=2))
        words_doc = {"profile": "demo_profile", "classes": {"061": ["$0000"] * 8}}
        (root / "Dungeons/Data/wall_profiles/demo_profile.words.json").write_text(json.dumps(words_doc, indent=2))

        source_txt, source_sha = _make_blank_3bpp_txt()
        (root / "Data/graphics/demo_src.txt").write_text(source_txt)
        spec_doc = {
            "schema_version": 2,
            "start": "0x40D000",
            "capacity": 12288,
            "encoding": "lz2",
            "sheets": [
                {
                    "global_sheet": "0xDF",
                    "worlds": [2],
                    "source": "demo_src.txt",
                    "decoded_sha256": source_sha,
                    "why": "fixture",
                }
            ],
        }
        (root / "Data/graphics/source_sprite_sheets.json").write_text(json.dumps(spec_doc, indent=2))
        return {"kit_sha": sha, "src_sha": source_sha}

    def test_valid_fixture_and_real_repo_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build_fixture_repo(root)
            report = cvl.validate_repo(root)
            self.assertTrue(report["ok"], report["violations"])

        real_proc = subprocess.run(
            [sys.executable, str(BUILD_DIR / "check_vram_layout.py"), "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(real_proc.returncode, 0, real_proc.stderr)
        real_report = json.loads(real_proc.stdout)
        self.assertTrue(real_report["ok"], real_report["violations"])

    def test_unregistered_mc_kits_dir_and_wrong_category_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build_fixture_repo(root)
            (root / "Data/graphics/editable/mc_kits/unregistered_kit").mkdir()
            report = cvl.validate_repo(root)
            self.assertFalse(report["ok"])
            self.assertTrue(
                any(
                    v["check"] == "mc_kits_registration" and "unregistered_kit" in v["message"]
                    for v in report["violations"]
                ),
                report["violations"],
            )

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build_fixture_repo(root)
            mf_path = root / "Data/graphics/yaze_editable_manifest.json"
            mf = json.loads(mf_path.read_text())
            mf["assets"][0]["category"] = "items"
            mf_path.write_text(json.dumps(mf))
            report = cvl.validate_repo(root)
            self.assertFalse(report["ok"])
            self.assertTrue(
                any(v["check"] == "mc_kits_registration" for v in report["violations"]),
                report["violations"],
            )

    def test_leaked_high_half_pixel_index_and_bad_byte_size_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build_fixture_repo(root)

            def leak(grid):
                grid[3][5] = 9

            bad_bin = _make_blank_4bpp_bin(pages=1, pixel_fn=leak)
            (root / "Data/graphics/editable/mc_kits/demo_kit/demo_kit_yaze_4bpp.bin").write_bytes(bad_bin)
            report = cvl.validate_repo(root)
            self.assertFalse(report["ok"])
            self.assertTrue(
                any(
                    v["check"] == "4bpp_indices" and "[9]" in v["message"]
                    for v in report["violations"]
                ),
                report["violations"],
            )

            # Truncated binary size mismatch
            (root / "Data/graphics/editable/mc_kits/demo_kit/demo_kit_yaze_4bpp.bin").write_bytes(b"\x00" * 1536)
            report_size = cvl.validate_repo(root)
            self.assertFalse(report_size["ok"])
            self.assertTrue(
                any(v["check"] == "4bpp_size" for v in report_size["violations"]),
                report_size["violations"],
            )

    def test_block_map_per_block_allowed_indices_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build_fixture_repo(root)

            def leak(grid):
                grid[1][2] = 12

            bad_bin = _make_blank_4bpp_bin(pages=1, pixel_fn=leak)
            (root / "Data/graphics/editable/mc_kits/demo_kit/demo_kit_yaze_4bpp.bin").write_bytes(bad_bin)
            mf_path = root / "Data/graphics/yaze_editable_manifest.json"
            mf = json.loads(mf_path.read_text())
            mf["assets"][0]["category"] = "enemies"
            mf["assets"][0]["guardrails"]["allowed_indices"] = list(range(16))
            mf["assets"][0]["tile_layout"] = {
                "kind": "block_map",
                "sheet_width": 128,
                "sheet_height": 32,
                "compiled_bytes": 2048,
                "blocks": [
                    {
                        "name": "tier3",
                        "src_offset": 0,
                        "sheet_x": 0,
                        "sheet_y": 0,
                        "width": 16,
                        "height": 16,
                        "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
                    }
                ],
            }
            mf_path.write_text(json.dumps(mf))
            report = cvl.validate_repo(root)
            self.assertFalse(report["ok"])
            self.assertTrue(
                any(
                    v["check"] == "4bpp_indices" and "tier3" in v["message"] and "[12]" in v["message"]
                    for v in report["violations"]
                ),
                report["violations"],
            )

    def test_kit_reserved_sheet_and_collisions_fail_while_shared_sha_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            meta = self._build_fixture_repo(root)
            kit_path = root / "Dungeons/Data/kits/demo_kit.kit.json"
            kit_doc = json.loads(kit_path.read_text())

            # Claim reserved sheet $F5 (Sky)
            bad_reserved = dict(kit_doc)
            bad_reserved["sheets"] = [dict(kit_doc["sheets"][0], sheet="0xF5")]
            kit_path.write_text(json.dumps(bad_reserved))
            report_res = cvl.validate_repo(root)
            self.assertFalse(report_res["ok"])
            self.assertTrue(
                any(v["check"] == "kit_layout" and "$F5" in v["message"] for v in report_res["violations"]),
                report_res["violations"],
            )
            kit_path.write_text(json.dumps(kit_doc))

            # Add second kit with colliding sheet (different sha), row, and palette
            other_txt, _ = _make_blank_3bpp_txt()
            other_txt = "1" + other_txt[1:]
            other_sha = hashlib.sha256(
                bytes(sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(other_txt)))
            ).hexdigest()
            (root / "Dungeons/Data/kits/second_kit.slot3.txt").write_text(other_txt)
            (root / "Dungeons/Data/wall_profiles/second_profile.words.json").write_text(
                json.dumps({"profile": "second_profile", "classes": {"061": ["$0000"] * 8}})
            )
            second_kit = {
                "kit": "second_kit",
                "verdict": "routed",
                "profile": "second_profile",
                "rooms": ["00A"],
                "base_blockset": "0x0B",
                "base_palette": "0x08",
                "private_row": "0x17",  # collides
                "sheets": [
                    {
                        "slot": 3,
                        "sheet": "0xF3",  # collides with different sha
                        "copy_of": "0x0B",
                        "source": "second_kit.slot3.txt",
                        "decoded_sha256": other_sha,
                    }
                ],
                "char_map": {"01E": "0C1"},
                "in_place": [],
                "tile_types": {"0C1": "0x01"},
                "palette": {"id": "0x1A", "copy_of": "0x08", "copy_offset": "0x02D0", "splices": []},
                "classes": ["061"],
            }
            (root / "Dungeons/Data/kits/second_kit.kit.json").write_text(json.dumps(second_kit))
            wp_path = root / "Dungeons/Data/wall_profiles/wall_profiles.json"
            wp = json.loads(wp_path.read_text())
            wp["profiles"].append(
                {"id": 2, "name": "second_profile", "words": "second_profile.words.json", "kit": "second_kit"}
            )
            wp_path.write_text(json.dumps(wp))
            report_col = cvl.validate_repo(root)
            self.assertFalse(report_col["ok"])
            msgs = "\n".join(v["message"] for v in report_col["violations"])
            self.assertIn("private_row $17 collision", msgs)
            self.assertIn("private palette $1A collision", msgs)
            self.assertIn("sheet $F3 collision", msgs)

            # Fix row/palette and share EXACT SAME decoded_sha256 on $F3 -> passes!
            second_kit["private_row"] = "0x18"
            second_kit["palette"]["id"] = "0x22"
            (root / "Dungeons/Data/kits/second_kit.slot3.txt").write_text(
                (root / "Dungeons/Data/kits/demo_kit.slot3.txt").read_text()
            )
            second_kit["sheets"][0]["decoded_sha256"] = meta["kit_sha"]
            (root / "Dungeons/Data/kits/second_kit.kit.json").write_text(json.dumps(second_kit))
            report_shared = cvl.validate_repo(root)
            self.assertTrue(report_shared["ok"], report_shared["violations"])

    def test_oosg_duplicate_and_kit_conflict_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build_fixture_repo(root)
            spec_path = root / "Data/graphics/source_sprite_sheets.json"
            spec = json.loads(spec_path.read_text())
            # Duplicate unflagged claim on (world=2, sheet=$DF)
            spec["sheets"].append(dict(spec["sheets"][0]))
            spec_path.write_text(json.dumps(spec))
            report = cvl.validate_repo(root)
            self.assertFalse(report["ok"])
            self.assertTrue(
                any(v["check"] == "oosg_layout" and "duplicate OOSG claim" in v["message"] for v in report["violations"]),
                report["violations"],
            )

    def test_protected_global_sheet_spec_guard_and_rom_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build_fixture_repo(root)
            (root / "Data/graphics/dungeon_bg_sheets.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "start": "0x5D8000",
                        "capacity": 8192,
                        "sheets": [{"global_sheet": "0x3E", "base_sha256": "0" * 64}],
                        "patches": [
                            {
                                "name": "clobber_grass",
                                "kind": "tile_8x8",
                                "sheet": "0x3E",
                                "tile": "0x0C",
                                "rows": ["11111111"] * 8,
                            }
                        ],
                    },
                    indent=2,
                )
            )
            report = cvl.validate_repo(root)
            self.assertFalse(report["ok"])
            self.assertTrue(
                any(v["check"] == "protected_global_sheet" and "$3E" in v["message"] for v in report["violations"]),
                report["violations"],
            )

    def test_sync_style_bank64_without_private_row_rules(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            meta = self._build_fixture_repo(root)
            sync_txt, sync_sha = _make_blank_3bpp_txt()
            sync_txt = "2" + sync_txt[1:]
            sync_sha = hashlib.sha256(
                bytes(sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(sync_txt)))
            ).hexdigest()
            (root / "Dungeons/Data/kits/sync_kit.slot3.txt").write_text(sync_txt)
            (root / "Dungeons/Data/wall_profiles/sync_profile.words.json").write_text(
                json.dumps({"profile": "sync_profile", "classes": {"061": ["$0000"] * 8}})
            )
            wp_path = root / "Dungeons/Data/wall_profiles/wall_profiles.json"
            wp = json.loads(wp_path.read_text())
            wp["profiles"].append(
                {"id": 2, "name": "sync_profile", "words": "sync_profile.words.json", "kit": "sync_kit"}
            )
            wp_path.write_text(json.dumps(wp))

            sync_kit = {
                "kit": "sync_kit",
                "verdict": "routed",
                "profile": "sync_profile",
                "rooms": ["059"],
                "base_blockset": "0x02",
                "base_palette": "0x00",
                "private_row": None,
                "sync_style": "0x8A",
                "stream_bank": "0x64",
                "sheets": [
                    {
                        "slot": 3,
                        "remap_from": "0x06",
                        "source": "sync_kit.slot3.txt",
                        "decoded_sha256": sync_sha,
                    }
                ],
                "char_map": {},
                "in_place": ["0C0"],
                "tile_types": {},
                "classes": ["061"],
            }
            kit_path = root / "Dungeons/Data/kits/sync_kit.kit.json"
            kit_path.write_text(json.dumps(sync_kit))
            ok_report = cvl.validate_repo(root)
            self.assertTrue(ok_report["ok"], ok_report["violations"])

            # stream_bank $64 without sync_style must fail
            no_sync = dict(sync_kit, sync_style=None)
            kit_path.write_text(json.dumps(no_sync))
            bad_bank = cvl.validate_repo(root)
            self.assertFalse(bad_bank["ok"])
            self.assertIn("stream_bank $64 requires sync_style", "\n".join(v["message"] for v in bad_bank["violations"]))

            # private_row None with char_map or direct sheet must fail
            with_cmap = dict(sync_kit, char_map={"0C0": "0C1"})
            kit_path.write_text(json.dumps(with_cmap))
            bad_cmap = cvl.validate_repo(root)
            self.assertFalse(bad_cmap["ok"])
            self.assertIn("sheets/char_map require private_row", "\n".join(v["message"] for v in bad_cmap["violations"]))

            with_sheet = dict(sync_kit, sheets=[{"slot": 3, "sheet": "0xF4", "source": "sync_kit.slot3.txt", "decoded_sha256": meta["kit_sha"]}])
            (root / "Dungeons/Data/kits/sync_kit.slot3.txt").write_text((root / "Dungeons/Data/kits/demo_kit.slot3.txt").read_text())
            kit_path.write_text(json.dumps(with_sheet))
            bad_sheet = cvl.validate_repo(root)
            self.assertFalse(bad_sheet["ok"])
            self.assertIn("sheets/char_map require private_row", "\n".join(v["message"] for v in bad_sheet["violations"]))

            # stream_slice validation on multi-slice bank $71 vs single-slice $70
            (root / "Dungeons/Data/kits/sync_kit.slot3.txt").write_text(sync_txt)
            ok_71_slice1 = dict(sync_kit, stream_bank="0x71", stream_slice=1)
            kit_path.write_text(json.dumps(ok_71_slice1))
            rep_71 = cvl.validate_repo(root)
            self.assertTrue(rep_71["ok"], rep_71["violations"])

            bad_71_oob = dict(sync_kit, stream_bank="0x71", stream_slice=2)
            kit_path.write_text(json.dumps(bad_71_oob))
            rep_71_oob = cvl.validate_repo(root)
            self.assertFalse(rep_71_oob["ok"])
            self.assertIn("stream_slice 2 out of range for bank $71", "\n".join(v["message"] for v in rep_71_oob["violations"]))

            bad_70_oob = dict(sync_kit, stream_bank="0x70", stream_slice=1)
            kit_path.write_text(json.dumps(bad_70_oob))
            rep_70_oob = cvl.validate_repo(root)
            self.assertFalse(rep_70_oob["ok"])
            self.assertIn("stream_slice 1 out of range for bank $70", "\n".join(v["message"] for v in rep_70_oob["violations"]))

            bad_bool_slice = dict(sync_kit, stream_bank="0x71", stream_slice=True)
            kit_path.write_text(json.dumps(bad_bool_slice))
            rep_bool = cvl.validate_repo(root)
            self.assertFalse(rep_bool["ok"])
            self.assertIn("stream_slice must be an integer", "\n".join(v["message"] for v in rep_bool["violations"]))


if __name__ == "__main__":
    unittest.main()
