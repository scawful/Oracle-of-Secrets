#!/usr/bin/env python3
"""Unit tests for Minish Cap & Oracle of Seasons Roc's Cape icon variants."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
GEN_DIR = ROOT / "Scripts/Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import build_rocs_cape_icon_variants as variants  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

VARIANTS_DIR = ROOT / "Data/graphics/items/rocs_cape_variants"
CURR_2BPP = ROOT / "Data/graphics/items/rocs_cape.2bpp"


class TestRocsCapeVariants(unittest.TestCase):
    def test_01_cli_check_exits_zero(self) -> None:
        res = subprocess.run(
            [sys.executable, str(GEN_DIR / "build_rocs_cape_icon_variants.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"--check failed:\n{res.stdout}\n{res.stderr}")
        self.assertIn("OK:", res.stdout)

    def test_02_temp_generate_check_and_preview(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            out_dir = tmp / "variants"
            preview_png = tmp / "gallery.png"
            r_gen = subprocess.run(
                [
                    sys.executable,
                    str(GEN_DIR / "build_rocs_cape_icon_variants.py"),
                    "--out-dir", str(out_dir),
                    "--preview", str(preview_png),
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_gen.returncode, 0, r_gen.stderr)
            self.assertTrue(preview_png.is_file())
            with Image.open(preview_png) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertGreater(im.width, 600)
                self.assertGreater(im.height, 250)

            r_chk = subprocess.run(
                [
                    sys.executable,
                    str(GEN_DIR / "build_rocs_cape_icon_variants.py"),
                    "--out-dir", str(out_dir),
                    "--check",
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_chk.returncode, 0, r_chk.stderr)

    def test_03_2bpp_sizes_bounds_and_roundtrip(self) -> None:
        self.assertEqual(len(variants.HUD_VARIANTS), 6)
        for hspec in variants.HUD_VARIANTS:
            with self.subTest(variant=hspec.short_id):
                p = VARIANTS_DIR / hspec.filename
                self.assertTrue(p.is_file(), f"Missing {p}")
                raw = p.read_bytes()
                self.assertEqual(len(raw), 64)

                decoded = variants.decode_2bpp_16x16(raw)
                expected = variants.parse_2bpp_grid(hspec.rows, hspec.short_id, symmetric=hspec.symmetric)
                self.assertEqual(decoded, expected)
                self.assertEqual(variants.encode_2bpp_16x16(decoded), raw)

                vals = {v for row in decoded for v in row}
                self.assertTrue(vals.issubset({0, 1, 2, 3}))
                if hspec.pal_top == 6:
                    self.assertEqual(decoded[0][0], 0)
                    self.assertEqual(vals, {0, 1, 2, 3})
                else:
                    self.assertEqual(decoded[0][0], 3)
                    self.assertTrue(vals.issubset({1, 2, 3}))

                # Split-palette variants C and D must not mix palette-1 colors across y=7/8 seam.
                if hspec.pal_top != hspec.pal_bot:
                    self.assertTrue(set(decoded[7]).issubset({2, 3}))

    def test_04_4bpp_sizes_bounds_and_yaze_roundtrip(self) -> None:
        self.assertEqual(len(variants.SPRITE_VARIANTS), 5)
        allowed = {0, 9, 10, 11, 12, 13, 14, 15}
        for sspec in variants.SPRITE_VARIANTS:
            with self.subTest(variant=sspec.short_id):
                p_4bpp = VARIANTS_DIR / sspec.filename
                p_png = VARIANTS_DIR / sspec.editable_png_name
                p_bin = VARIANTS_DIR / sspec.yaze_bin_name
                p_pal = VARIANTS_DIR / sspec.yaze_pal_name
                for p in (p_4bpp, p_png, p_bin, p_pal):
                    self.assertTrue(p.is_file(), f"Missing {p}")

                raw = p_4bpp.read_bytes()
                self.assertEqual(len(raw), 128)
                self.assertEqual(p_bin.stat().st_size, 2048)
                self.assertEqual(p_pal.stat().st_size, 32)

                decoded = variants.decode_4bpp_16x16(raw)
                expected = variants.parse_4bpp_grid(
                    sspec.rows, sspec.cmap, sspec.short_id, symmetric=sspec.symmetric
                )
                self.assertEqual(decoded, expected)
                self.assertEqual(variants.encode_4bpp_16x16(decoded), raw)

                vals = {v for row in decoded for v in row}
                self.assertTrue(vals.issubset(allowed), f"Unexpected 4bpp indices: {sorted(vals - allowed)}")

                with Image.open(p_png) as im:
                    self.assertEqual(im.mode, "P")
                    self.assertEqual(im.size, (128, 40))
                    self.assertEqual(im.info.get("transparency"), 0)

                png_grid = kit.decode_editable_png(p_png, expected_height=32)
                bin_grid = kit.decode_yaze_4bpp_sheet(p_bin.read_bytes(), expected_height=32)
                self.assertEqual(png_grid, bin_grid)

                block = kit.BlockSpec(sspec.slug, 0, 0, 0, 16, 16)
                repacked = kit.sheet_to_compiled_4bpp(
                    png_grid,
                    [block],
                    compiled_bytes=128,
                    allowed_indices=allowed,
                    strict_gutters=True,
                )
                self.assertEqual(repacked, raw)

                # Verify RGBA + bottom strip import parity too
                with tempfile.TemporaryDirectory() as td:
                    rgba_path = Path(td) / "rgba_strip.png"
                    Image.open(p_png).convert("RGBA").save(rgba_path)
                    rgba_grid = kit.decode_editable_png(rgba_path, expected_height=32)
                    self.assertEqual(rgba_grid, png_grid)

                pal_words = kit.decode_bgr555_pal(p_pal.read_bytes())
                self.assertEqual(tuple(pal_words), kit.BUILTIN_PALETTES_BGR555[sspec.palette_key])

    def test_05_manifest_contract_and_wired_variant_a_parity(self) -> None:
        manifest_path = VARIANTS_DIR / "manifest.json"
        self.assertTrue(manifest_path.is_file())
        mf = json.loads(manifest_path.read_text())

        curr_sha = hashlib.sha256(CURR_2BPP.read_bytes()).hexdigest()
        self.assertEqual(mf["references"]["current_rocs_cape_2bpp_sha256"], curr_sha)

        hud_by_id = {entry["id"]: entry for entry in mf["hud_2bpp_variants"]}
        self.assertEqual(set(hud_by_id), {"A", "B", "C", "D", "E", "F"})
        self.assertEqual(curr_sha, hud_by_id["A"]["sha256"])
        self.assertEqual(hud_by_id["A"]["tilemap_words_hex"], ["$2C40", "$2C41", "$2C42", "$2C43"])
        self.assertEqual(hud_by_id["B"]["tilemap_words_hex"], ["$2440", "$2441", "$2442", "$2443"])
        self.assertTrue(hud_by_id["B"]["drop_in_jump_feather_l2"])
        self.assertEqual(hud_by_id["C"]["tilemap_words_hex"], ["$2840", "$2841", "$2C42", "$2C43"])
        self.assertEqual(hud_by_id["D"]["tilemap_words_hex"], ["$2840", "$2841", "$2442", "$2443"])
        self.assertEqual(hud_by_id["E"]["tilemap_words_hex"], ["$3840", "$3841", "$3842", "$3843"])
        self.assertEqual(hud_by_id["F"]["tilemap_words_hex"], ["$2440", "$2441", "$2442", "$2443"])
        self.assertTrue(hud_by_id["F"]["drop_in_jump_feather_l2"])

        for entry in mf["hud_2bpp_variants"]:
            data = (VARIANTS_DIR / entry["file"]).read_bytes()
            self.assertEqual(len(data), entry["bytes"])
            self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])

        sprite_by_id = {entry["id"]: entry for entry in mf["sprite_4bpp_variants"]}
        self.assertEqual(set(sprite_by_id), {"S1", "S2", "S3", "S4_red", "S4_blue"})
        self.assertEqual(sprite_by_id["S1"]["oam_palette_bits"], "$04")
        self.assertEqual(sprite_by_id["S2"]["oam_palette_bits"], "$08")
        self.assertEqual(sprite_by_id["S3"]["oam_palette_bits"], "$02")
        self.assertEqual(sprite_by_id["S4_red"]["oam_palette_bits"], "$08")
        self.assertEqual(sprite_by_id["S4_blue"]["oam_palette_bits"], "$04")

        for entry in mf["sprite_4bpp_variants"]:
            data = (VARIANTS_DIR / entry["file"]).read_bytes()
            self.assertEqual(len(data), entry["bytes"])
            self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])
            for rel in entry["yaze_editable"].values():
                self.assertTrue((VARIANTS_DIR / rel).is_file(), f"Missing editable file {rel}")


if __name__ == "__main__":
    unittest.main()
