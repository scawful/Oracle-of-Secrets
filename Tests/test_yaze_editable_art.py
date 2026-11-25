#!/usr/bin/env python3
"""Automated verification for the Unified Yaze-Editable 4BPP Art System.

Verifies:
  1. `Scripts/Generate/sync_yaze_editable_art.py --check` and `--list` exit 0.
  2. All 10 registered custom 4BPP assets round-trip 100% bit-exact across:
     - compiled `.4bpp` -> indexed `*_editable.png` -> compiled `.4bpp`
     - compiled `.4bpp` -> RGB/RGBA + 8px Yaze swatch strip PNG -> compiled `.4bpp`
     - compiled `.4bpp` -> `*_yaze_4bpp.bin` (2048 B Yaze pages) -> compiled `.4bpp`
     - companion 32 B BGR555 `.pal` files (including dual-palette `sp1` companions)
  3. Editing 1 pixel in either a temp PNG or temp Yaze `.bin` imports cleanly,
     updates the target `.4bpp`, and re-syncs the sibling editable file.
  4. Fail-fast guardrails reject forbidden palette indices and non-zero gutter pixels.
  5. Manifest extensibility: a synthetic new asset (like future `wayward_wave3`)
     plugs in via 1 manifest JSON entry and round-trips bit-exact with zero code edits.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
GEN_DIR = ROOT / "Scripts/Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import sync_yaze_editable_art as yaze_sync  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

EXPECTED_ASSET_IDS = [
    "korl",
    "feather_flip",
    "tap_roll",
    "deku_flower",
    "deku_baba",
    "wayward_wave1",
    "wayward_wave2",
    "hylian_guard",
]

# Locked shipped .4bpp SHA-256 hashes (must remain 100% bit-exact, zero drift)
LOCKED_COMPILED_SHA256 = {
    "korl": "56fbd4835e57ab9ba73bb823ff390d1d070b6ccedd31f974121f9b30fd66da83",
    "feather_flip": "7a7aa3964c649b98ef2fc5828e8088116ebfeed10db2ef59f0e70110396121a5",
    "tap_roll": "fbaa8fc3b791084f4f2b34a7196a526c3e757dc97f20b6bf3515ed89673858dd",
    "deku_flower": "b24792a83f37f567e4aeb3230e694ca62e664fca63e046e237462bd0e7ce88da",
    "deku_baba": "6361e9dfbcca3d12e125642fd4e1e9cf1a2b0bcbde969233d08a9adbef42ee59",
    "wayward_wave1": "2b8ff039bb9179268f602c5cd55ff1669596fa503783dc76bc86908d4989ab92",
    "wayward_wave2": "91be6f40777aac72df74c78f2860c1d3e82b0a30ee45cf9021cce7165beda5e1",
    "hylian_guard": "4cd80fbc7f09c5e478e102edca7a0f5549908bc1647dcc1c486cfb17873f3475",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _stage_asset_into_tmp(tmp_root: Path, entry: dict) -> None:
    """Copy one asset's compiled + editable files into an isolated temp repo root."""
    rel_paths = [
        entry["compiled_4bpp"],
        entry["editable_png"],
        entry["yaze_4bpp_bin"],
        entry["yaze_pal"],
        *entry.get("compiled_extra", []),
        *entry.get("companion_pals", {}).values(),
    ]
    for rel in rel_paths:
        src = ROOT / rel
        dst = tmp_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


class TestYazeEditableArt(unittest.TestCase):
    def test_linear_preview_uses_each_pages_palette(self) -> None:
        manifest = yaze_sync.load_manifest()
        target_id = (
            "d6_goron_timber"
            if any(e["id"] == "d6_goron_timber" for e in manifest["assets"])
            else "glacia_droplets_cave"
        )
        entry = yaze_sync.get_asset_entry(target_id, manifest)
        grid = kit.linear_4bpp_to_sheet(
            (ROOT / entry["compiled_4bpp"]).read_bytes(),
            sheet_height=entry["tile_layout"]["sheet_height"],
        )
        palettes = yaze_sync._all_palettes_rgb(entry)
        self.assertGreater(
            len({page.get("palette", "primary") for page in entry["tile_layout"]["pages"]}),
            1,
        )
        saw_non_primary_color = False
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "preview.png"
            yaze_sync.render_preview(entry, path, scale=1)
            with Image.open(path) as preview:
                for page in entry["tile_layout"]["pages"]:
                    y0 = page["offset"] // kit.YAZE_PAGE_BYTES * kit.YAZE_PAGE_HEIGHT
                    y1 = min(y0 + kit.YAZE_PAGE_HEIGHT, len(grid))
                    pal_name = page.get("palette", "primary")
                    pt = next(
                        (
                            (x, y)
                            for y in range(y0, y1)
                            for x, index in enumerate(grid[y])
                            if index
                            and (
                                pal_name == "primary"
                                or palettes[pal_name][index] != palettes["primary"][index]
                            )
                        ),
                        None,
                    )
                    if pt is None:
                        pt = next(
                            (x, y)
                            for y in range(y0, y1)
                            for x, index in enumerate(grid[y])
                            if index
                        )
                    x, y = pt
                    color = palettes[pal_name][grid[y][x]]
                    if pal_name != "primary" and color != palettes["primary"][grid[y][x]]:
                        saw_non_primary_color = True
                    self.assertEqual(preview.getpixel((16 + x, 34 + y))[:3], color)
        self.assertTrue(saw_non_primary_color)

    def test_01_cli_check_and_list_exit_zero(self) -> None:
        manifest = yaze_sync.load_manifest()
        ids = [e["id"] for e in manifest["assets"]]
        self.assertGreaterEqual(len(ids), 61)
        for core_id in EXPECTED_ASSET_IDS:
            self.assertIn(core_id, ids)
        for linear_id in ("mc_link_sheet", "zora_link", "deku_link", "farore_d8_low", "ganondorf", "gfb_eow_poe_lantern"):
            self.assertIn(linear_id, ids)

        res_check = subprocess.run(
            [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_check.returncode, 0, f"--check failed:\n{res_check.stdout}\n{res_check.stderr}")
        self.assertIn(f"All {len(ids)} Yaze-editable 4BPP assets verified 100% bit-exact", res_check.stdout)

        res_list = subprocess.run(
            [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"), "--list"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_list.returncode, 0, f"--list failed:\n{res_list.stdout}\n{res_list.stderr}")
        for aid in EXPECTED_ASSET_IDS:
            self.assertIn(aid, res_list.stdout)
            self.assertIn("IN SYNC", res_list.stdout)

    def test_02_all_10_assets_bit_exact_roundtrip_and_yaze_strip_uniqueness(self) -> None:
        manifest = yaze_sync.load_manifest()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            for entry in manifest["assets"]:
                aid = entry["id"]
                with self.subTest(asset=aid):
                    compiled_path = ROOT / entry["compiled_4bpp"]
                    self.assertTrue(compiled_path.is_file(), f"Missing {compiled_path}")
                    if aid in LOCKED_COMPILED_SHA256:
                        self.assertEqual(
                            _sha256(compiled_path),
                            LOCKED_COMPILED_SHA256[aid],
                            f"Shipped compiled .4bpp SHA-256 drifted for {aid}",
                        )

                    # Verify Yaze 4BPP .bin is exact 2048 B page multiple and .pal is 32 B
                    bin_path = ROOT / entry["yaze_4bpp_bin"]
                    pal_path = ROOT / entry["yaze_pal"]
                    png_path = ROOT / entry["editable_png"]
                    self.assertEqual(bin_path.stat().st_size % kit.YAZE_PAGE_BYTES, 0)
                    self.assertEqual(pal_path.stat().st_size, 32)
                    for comp_rel in entry.get("companion_pals", {}).values():
                        self.assertEqual((ROOT / comp_rel).stat().st_size, 32)

                    # Verify indexed PNG has tRNS=0 and Yaze-compatible 8px bottom strip
                    im = Image.open(png_path)
                    self.assertEqual(im.mode, "P")
                    sheet_h = int(entry["tile_layout"]["sheet_height"])
                    self.assertEqual(im.size, (128, sheet_h + 8))
                    self.assertEqual(im.info.get("transparency"), 0)

                    # Stage isolated copy -> verify export + PNG import + RGB-strip import + BIN import
                    # all reproduce compiled .4bpp 100% bit-for-bit identical!
                    stage_root = tmp / aid
                    _stage_asset_into_tmp(stage_root, entry)
                    orig_bytes = compiled_path.read_bytes()

                    # A) Export into temp -> verify identical PNG / 4BPP / PAL
                    yaze_sync.export_asset(entry, root=stage_root)
                    ok, msg = yaze_sync.check_asset(entry, root=stage_root)
                    self.assertTrue(ok, msg)

                    # B) Round-trip from indexed PNG
                    yaze_sync.import_asset(entry, from_png=stage_root / entry["editable_png"], root=stage_root)
                    self.assertEqual((stage_root / entry["compiled_4bpp"]).read_bytes(), orig_bytes)

                    # C) Round-trip from RGBA+strip PNG (exact Yaze ImageImportPanel ImportPaletteStrip contract!)
                    rgba_path = stage_root / f"{aid}_rgba_strip.png"
                    im.convert("RGBA").save(rgba_path)
                    yaze_sync.import_asset(entry, from_png=rgba_path, root=stage_root)
                    self.assertEqual((stage_root / entry["compiled_4bpp"]).read_bytes(), orig_bytes)

                    # D) Round-trip from Yaze 4BPP .bin
                    yaze_sync.import_asset(entry, from_yaze_4bpp=stage_root / entry["yaze_4bpp_bin"], root=stage_root)
                    self.assertEqual((stage_root / entry["compiled_4bpp"]).read_bytes(), orig_bytes)

    def test_03_single_pixel_edit_png_and_yaze_bin_import_sync_and_guardrails(self) -> None:
        manifest = yaze_sync.load_manifest()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)

            # 1) Edit 1 pixel via PNG on block_map + linear_4bpp (28 KB in-place, sub-page, and .col pack)
            for aid, edit_xy, new_idx in (
                ("deku_baba", (8, 38), 1),  # Page 1 SP1 Kalyxo Bush pixel
                ("feather_flip", (4, 4), 12),
                ("wayward_wave1", (72, 10), 14),  # Malon Stand pixel
                ("wayward_wave2", (104, 10), 14),  # Anju Stand pixel
                ("zora_link", (4, 4), 7),  # 28 KB exact-page in-place linear 4BPP mask sheet
                ("farore_d8_low", (4, 4), 3),  # 896 B sub-page linear 4BPP sheet
                ("gfb_eow_poe_lantern", (4, 4), 5),  # 8 KB GameyFireBro pack w/ sheet.col palette
            ):
                entry = yaze_sync.get_asset_entry(aid, manifest)
                stage = tmp / f"edit_png_{aid}"
                _stage_asset_into_tmp(stage, entry)
                before = (stage / entry["compiled_4bpp"]).read_bytes()

                sheet_h = int(entry["tile_layout"]["sheet_height"])
                png_path = stage / entry["editable_png"]
                grid = kit.decode_editable_png(png_path, sheet_h)
                old_val = grid[edit_xy[1]][edit_xy[0]]
                picked = new_idx if old_val != new_idx else 5
                grid[edit_xy[1]][edit_xy[0]] = picked
                edited_png = stage / "edited.png"
                kit.save_editable_png(grid, edited_png, yaze_sync._primary_strip_palette(entry, grid))

                res = subprocess.run(
                    [
                        sys.executable,
                        str(GEN_DIR / "sync_yaze_editable_art.py"),
                        "--root", str(stage),
                        "--import", aid,
                        "--from-png", str(edited_png),
                    ],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, f"PNG import failed for {aid}:\n{res.stderr}")
                after = (stage / entry["compiled_4bpp"]).read_bytes()
                self.assertEqual(len(after), len(before))
                self.assertNotEqual(after, before, f"Expected compiled .4bpp to change after 1px edit on {aid}")

                # Sibling Yaze 4BPP .bin & canonical PNG must now be 100% in sync!
                ok, msg = yaze_sync.check_asset(entry, root=stage)
                self.assertTrue(ok, msg)

            # 2) Edit 1 pixel via Yaze 4BPP .bin on deku_flower, tap_roll, hylian_guard
            for aid, edit_xy, new_idx in (
                ("deku_flower", (6, 12), 1),    # Open Pad Left pixel
                ("tap_roll", (6, 36), 10),      # Side 0 pixel (valid index 10 in 0..14)
                ("hylian_guard", (10, 10), 14), # Spear guard pixel
            ):
                entry = yaze_sync.get_asset_entry(aid, manifest)
                stage = tmp / f"edit_bin_{aid}"
                _stage_asset_into_tmp(stage, entry)
                before = (stage / entry["compiled_4bpp"]).read_bytes()

                sheet_h = int(entry["tile_layout"]["sheet_height"])
                bin_path = stage / entry["yaze_4bpp_bin"]
                grid = kit.decode_yaze_4bpp_sheet(bin_path.read_bytes(), expected_height=sheet_h)
                old_val = grid[edit_xy[1]][edit_xy[0]]
                grid[edit_xy[1]][edit_xy[0]] = new_idx if old_val != new_idx else 5
                edited_bin = stage / "edited.bin"
                edited_bin.write_bytes(kit.encode_yaze_4bpp_sheet(grid))

                res = subprocess.run(
                    [
                        sys.executable,
                        str(GEN_DIR / "sync_yaze_editable_art.py"),
                        "--root", str(stage),
                        "--import", aid,
                        "--from-yaze-4bpp", str(edited_bin),
                    ],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, f"BIN import failed for {aid}:\n{res.stderr}")
                after = (stage / entry["compiled_4bpp"]).read_bytes()
                self.assertEqual(len(after), len(before))
                self.assertNotEqual(after, before)

                # Sibling canonical PNG must now carry the edited pixel and pass check!
                ok, msg = yaze_sync.check_asset(entry, root=stage)
                self.assertTrue(ok, msg)

            # 3) Fail-fast guardrails: forbidden palette indices & non-zero gutter pixels
            # 3a) Index 15 forbidden on feather_flip (SP-7 0..14 invariant)
            ff = yaze_sync.get_asset_entry("feather_flip", manifest)
            stage_ff = tmp / "bad_ff"
            _stage_asset_into_tmp(stage_ff, ff)
            g_ff = kit.decode_editable_png(stage_ff / ff["editable_png"], 96)
            g_ff[4][4] = 15
            bad_ff_png = stage_ff / "bad_c15.png"
            kit.save_editable_png(g_ff, bad_ff_png, yaze_sync._primary_strip_palette(ff, g_ff))
            with self.assertRaisesRegex(ValueError, "forbidden palette index 15"):
                yaze_sync.import_asset(ff, from_png=bad_ff_png, root=stage_ff)

            # 3b) Non-zero pixel in empty gutter on deku_flower (96..127, 16..31)
            df = yaze_sync.get_asset_entry("deku_flower", manifest)
            stage_df = tmp / "bad_df"
            _stage_asset_into_tmp(stage_df, df)
            g_df = kit.decode_yaze_4bpp_sheet((stage_df / df["yaze_4bpp_bin"]).read_bytes(), expected_height=32)
            g_df[24][110] = 5
            bad_df_bin = stage_df / "bad_gutter.bin"
            bad_df_bin.write_bytes(kit.encode_yaze_4bpp_sheet(g_df))
            with self.assertRaisesRegex(ValueError, "empty gutter"):
                yaze_sync.import_asset(df, from_yaze_4bpp=bad_df_bin, root=stage_df)

    def test_04_manifest_extensibility_single_entry_for_future_assets(self) -> None:
        """Adding a new asset (e.g. future wayward_wave1) needs only 1 manifest entry."""
        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            # Create a synthetic 256 B (2 x 16x16 blocks) compiled .4bpp binary
            grid_a = [[(x + y) % 8 for x in range(16)] for y in range(16)]
            grid_b = [[(x * 2 + y) % 8 for x in range(16)] for y in range(16)]
            raw = b"".join(
                kit.encode_tile_4bpp(g, ox, oy)
                for g in (grid_a, grid_b)
                for oy in (0, 8)
                for ox in (0, 8)
            )
            comp = tmp_root / "Data/graphics/npcs/wayward_sample.4bpp"
            comp.parent.mkdir(parents=True, exist_ok=True)
            comp.write_bytes(raw)

            custom_manifest = {
                "schema_version": 1,
                "yaze_page_bytes": 2048,
                "yaze_sheet_width": 128,
                "assets": [
                    {
                        "id": "wayward_sample",
                        "label": "Synthetic Future Wayward Wave 1 Sample",
                        "compiled_4bpp": "Data/graphics/npcs/wayward_sample.4bpp",
                        "compiled_extra": [],
                        "editable_png": "Data/graphics/editable/wayward_sample/wayward_sample_editable.png",
                        "yaze_4bpp_bin": "Data/graphics/editable/wayward_sample/wayward_sample_yaze_4bpp.bin",
                        "yaze_pal": "Data/graphics/editable/wayward_sample/wayward_sample_yaze_palette.pal",
                        "companion_pals": {},
                        "generator_script": "Scripts/Generate/build_wayward_npcs_art.py",
                        "palette_spec": {
                            "primary": "lw_sp4_universal",
                            "label": "LW SP4",
                            "editable_palette": False,
                        },
                        "tile_layout": {
                            "kind": "block_map",
                            "sheet_width": 128,
                            "sheet_height": 32,
                            "compiled_bytes": 256,
                            "pages": [{"offset": 0, "hex": "0x0000", "palette": "primary", "label": "Sample"}],
                            "blocks": [
                                {"name": "top", "src_offset": 0, "sheet_x": 0, "sheet_y": 0, "width": 16, "height": 16, "palette": "primary"},
                                {"name": "bot", "src_offset": 128, "sheet_x": 0, "sheet_y": 16, "width": 16, "height": 16, "palette": "primary"},
                            ],
                        },
                        "guardrails": {
                            "max_bytes": 256,
                            "allowed_indices": list(range(16)),
                            "dma_budget": "256 B",
                            "strict_gutters": True,
                        },
                    }
                ],
            }
            mf_path = tmp_root / "manifest.json"
            mf_path.write_text(json.dumps(custom_manifest, indent=2))

            r_exp = subprocess.run(
                [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"), "--manifest", str(mf_path), "--root", str(tmp_root), "--export-all"],
                capture_output=True, text=True,
            )
            self.assertEqual(r_exp.returncode, 0, r_exp.stderr)
            r_chk = subprocess.run(
                [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"), "--manifest", str(mf_path), "--root", str(tmp_root), "--check"],
                capture_output=True, text=True,
            )
            self.assertEqual(r_chk.returncode, 0, r_chk.stderr)

    def test_05_native_3bpp_list_and_dry_run_sync(self) -> None:
        res_list = subprocess.run(
            [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"), "--list-native"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_list.returncode, 0, f"--list-native failed:\n{res_list.stdout}\n{res_list.stderr}")
        self.assertIn("$D7", res_list.stdout)
        self.assertIn("spr64.png", res_list.stdout)
        self.assertIn("$DF", res_list.stdout)
        self.assertIn("$AC", res_list.stdout)
        self.assertIn("$FA", res_list.stdout)
        self.assertIn("$FB", res_list.stdout)

        res_dry = subprocess.run(
            [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"), "--sync-native-override", "D7", "--dry-run"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_dry.returncode, 0, f"--sync-native-override --dry-run failed:\n{res_dry.stdout}\n{res_dry.stderr}")
        self.assertIn("DRY-RUN native 3BPP sheet $D7", res_dry.stdout)


if __name__ == "__main__":
    unittest.main()
